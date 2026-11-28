"""Idempotent JSONL-to-Postgres importer for all 6 legacy StewardIQ file stores (Feature F04, Rule R3).

Migrates:
1. ``programmes/events.jsonl`` -> ``stw_programmes`` + ``stw_programme_lifecycle_events``
2. ``tier_assignments.jsonl`` + ``bilateral_picks.jsonl`` -> ``stw_tier_assignments``
3. ``policies/`` (house, ``clients/<id>/policies/``, ``themes/<id>/policies/``) ``v*.json`` + ``activations.jsonl``
   -> ``stw_policy_versions``
4. ``notes/notes.jsonl`` -> ``stw_notes``
5. ``triggers/events.jsonl`` -> ``stw_triggers``
6. ``selection/<cycle>/*.jsonl`` -> ``stw_selection_reviews``

Safe to re-run repeatedly (idempotent via content-hash ``(source, external_id)`` keys) and resilient to
incremental appends, duplicate lines, empty/missing directories, and damaged/truncated JSONL lines.
Never writes to or deletes source files.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import unquote

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from arp.db.session import engine
from arp.schemas.common import new_id
from arp.stewardship.stores._common import (
    ensure_builtin_programmes,
    fmt_ts,
    parse_ts,
    resolve_company_uuid,
)
from arp.stewardship.stores.programmes_store import infer_exit_reason_code, programme_id_from_name
from arp.stewardship.stores.triggers_store import PostgresTriggerStore, trigger_id_for
from arp.storage.stewardship_models import (
    StwNoteModel,
    StwPolicyVersionModel,
    StwProgrammeLifecycleEventModel,
    StwProgrammeModel,
    StwSelectionReviewModel,
    StwTierAssignmentModel,
    StwTriggerModel,
)

logger = logging.getLogger(__name__)
IMPORT_SOURCE = "jsonl_import"


@dataclass
class StewardshipImportReport:
    counts: dict[str, int] = field(
        default_factory=lambda: {
            "programmes": 0,
            "programme_events": 0,
            "tier_assignments": 0,
            "bilateral_picks": 0,
            "policy_versions": 0,
            "policy_activations": 0,
            "notes": 0,
            "triggers": 0,
            "selection_rows": 0,
        }
    )
    skipped_duplicates: int = 0
    skipped_malformed: list[str] = field(default_factory=list)
    unresolved_issuers: list[str] = field(default_factory=list)
    dry_run: bool = False


def _content_hash(prefix: str, payload: object) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return f"{prefix}:{hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:32]}"


def _valid_actor(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or cleaned.lower() == "model":
        return None
    return cleaned


def _iter_jsonl(path: Path, report: StewardshipImportReport) -> list[tuple[int, dict]]:
    if not path.exists():
        return []
    rows: list[tuple[int, dict]] = []
    for lineno, raw in enumerate(path.read_bytes().splitlines(), 1):
        if not raw.strip():
            continue
        try:
            obj = json.loads(raw.decode("utf-8"))
        except ValueError:
            msg = f"Skipped damaged line {lineno} in {path}"
            logger.warning(msg)
            report.skipped_malformed.append(msg)
            continue
        if not isinstance(obj, dict):
            msg = f"Skipped non-object line {lineno} in {path}"
            logger.warning(msg)
            report.skipped_malformed.append(msg)
            continue
        rows.append((lineno, obj))
    return rows


def _resolve_issuer(
    session: Session,
    issuer_id: str,
    report: StewardshipImportReport,
    *,
    strict_companies: bool,
    lei: str | None = None,
) -> tuple[bool, object]:
    """Return ``(ok, company_uuid)``. When ``strict_companies`` is True, unknown issuers are quarantined."""
    cuuid = resolve_company_uuid(session, issuer_id)
    if cuuid is None and lei:
        cuuid = resolve_company_uuid(session, lei)
    if cuuid is None:
        if issuer_id not in report.unresolved_issuers:
            report.unresolved_issuers.append(issuer_id)
        if strict_companies:
            return False, None
    return True, cuuid


def _row_issuer_and_lei(row: dict) -> tuple[str | None, str | None]:
    iid = row.get("issuer_id") or row.get("company_id") or row.get("lei")
    lei = row.get("lei") if isinstance(row.get("lei"), str) and row["lei"].strip() else None
    return (iid.strip() if isinstance(iid, str) and iid.strip() else None), lei


def _import_programmes(
    session: Session,
    root: Path,
    report: StewardshipImportReport,
    *,
    strict_companies: bool,
) -> None:
    ensure_builtin_programmes(session)
    path = root / "programmes" / "events.jsonl"
    known_progs = set(session.scalars(select(StwProgrammeModel.programme_id)).all())
    event_map = {
        "proposed": "PROPOSE",
        "removed": "REMOVE",
        "confirmed": "INCLUDE",
        "ended": "TERMINATE",
        "PROPOSE": "PROPOSE",
        "REMOVE": "REMOVE",
        "INCLUDE": "INCLUDE",
        "CONTINUE": "CONTINUE",
        "TERMINATE": "TERMINATE",
        "DECLINE_MONITOR": "DECLINE_MONITOR",
    }

    for seq, (lineno, row) in enumerate(_iter_jsonl(path, report), 1):
        kind = row.get("event") or row.get("action")
        pid = row.get("programme_id")
        actor = _valid_actor(row.get("by") or row.get("actor") or row.get("actor_id"))
        at_raw = row.get("at") or row.get("effective_at") or row.get("created_at")
        if not isinstance(kind, str) or not isinstance(pid, str) or not actor or not isinstance(at_raw, str):
            report.skipped_malformed.append(f"Invalid programme event at {path}:{lineno}")
            continue

        if kind == "created":
            name = row.get("name")
            if not isinstance(name, str) or not name.strip():
                report.skipped_malformed.append(f"Missing name at {path}:{lineno}")
                continue
            pid_clean = pid.strip() or programme_id_from_name(name)
            if pid_clean not in known_progs:
                stmt = (
                    pg_insert(StwProgrammeModel)
                    .values(
                        programme_id=pid_clean,
                        label=name.strip(),
                        built_in=False,
                        active=True,
                        created_by=actor,
                        created_at=parse_ts(at_raw),
                        extension_metadata={"display_name": name.strip(), "source": IMPORT_SOURCE},
                    )
                    .on_conflict_do_nothing(index_elements=["programme_id"])
                    .returning(StwProgrammeModel.programme_id)
                )
                if session.scalar(stmt) is not None:
                    report.counts["programmes"] += 1
                known_progs.add(pid_clean)
            continue

        action = event_map.get(kind) or event_map.get(kind.upper())
        iid, lei = _row_issuer_and_lei(row)
        if action is None or not iid or pid not in known_progs:
            report.skipped_malformed.append(f"Skipped programme event at {path}:{lineno}")
            continue
        ok, cuuid = _resolve_issuer(session, iid, report, strict_companies=strict_companies, lei=lei)
        if not ok:
            continue

        ext_id = _content_hash("prog", row)
        reason = row.get("reason") if isinstance(row.get("reason"), str) else None
        exit_code = row.get("exit_reason_code") or (infer_exit_reason_code(reason) if action == "TERMINATE" else None)
        company_name = row.get("company") or row.get("issuer_name") or iid
        stmt = (
            pg_insert(StwProgrammeLifecycleEventModel)
            .values(
                lifecycle_event_id=new_id("ple"),
                source=IMPORT_SOURCE,
                external_id=ext_id,
                company_uuid=cuuid,
                legacy_issuer_id=iid,
                company_name=str(company_name),
                programme_id=pid,
                action=action,
                exit_reason_code=exit_code,
                non_selection_rationale=reason,
                actor_id=actor,
                effective_at=parse_ts(at_raw),
                extension_metadata={"seq": seq, "imported_event": kind},
            )
            .on_conflict_do_nothing(constraint="uq_stw_programme_lifecycle_events_source_external_id")
            .returning(StwProgrammeLifecycleEventModel.lifecycle_event_id)
        )
        if session.scalar(stmt) is not None:
            report.counts["programme_events"] += 1
        else:
            report.skipped_duplicates += 1


def _import_tiers(
    session: Session,
    root: Path,
    report: StewardshipImportReport,
    *,
    strict_companies: bool,
) -> None:
    allowed_tiers = {
        "bilateral",
        "letter",
        "monitor",
        "thematic_collaborative",
        "priority_bilateral",
        "scaled_baseline",
        "systemic",
    }
    tier_path = root / "tier_assignments.jsonl"
    for seq, (lineno, row) in enumerate(_iter_jsonl(tier_path, report), 1):
        iid, lei = _row_issuer_and_lei(row)
        tier = row.get("tier")
        at_raw = row.get("assigned_at") or row.get("at")
        actor = _valid_actor(row.get("confirmed_by") or row.get("decided_by") or row.get("by") or "imported")
        if not iid or not isinstance(at_raw, str) or not actor:
            report.skipped_malformed.append(f"Invalid tier row at {tier_path}:{lineno}")
            continue
        if tier is not None and tier not in allowed_tiers:
            report.skipped_malformed.append(f"Invalid tier {tier!r} at {tier_path}:{lineno}")
            continue
        ok, cuuid = _resolve_issuer(session, iid, report, strict_companies=strict_companies, lei=lei)
        if not ok:
            continue
        ext_id = _content_hash("tier", row)
        stmt = (
            pg_insert(StwTierAssignmentModel)
            .values(
                assignment_id=new_id("tier"),
                source=IMPORT_SOURCE,
                external_id=ext_id,
                company_uuid=cuuid,
                legacy_issuer_id=iid,
                company_name=row.get("name") or row.get("issuer_name") if isinstance(row.get("name") or row.get("issuer_name"), str) else None,
                record_kind="assignment",
                tier=tier,
                rule=row.get("rule") if isinstance(row.get("rule"), str) else None,
                reason=row.get("reason") if isinstance(row.get("reason"), str) else "",
                inputs_json=row.get("inputs") if isinstance(row.get("inputs"), dict) else {},
                decided_by=actor,
                assigned_at=parse_ts(at_raw),
                extension_metadata={"seq": seq},
            )
            .on_conflict_do_nothing(constraint="uq_stw_tier_assignments_source_external_id")
            .returning(StwTierAssignmentModel.assignment_id)
        )
        if session.scalar(stmt) is not None:
            report.counts["tier_assignments"] += 1
        else:
            report.skipped_duplicates += 1

    pick_path = root / "bilateral_picks.jsonl"
    for seq, (lineno, row) in enumerate(_iter_jsonl(pick_path, report), 1):
        iid, lei = _row_issuer_and_lei(row)
        ev = row.get("event") or ("picked" if row.get("pick_id") or row.get("picked_by") else None)
        actor = _valid_actor(row.get("by") or row.get("picked_by") or "imported")
        if not iid or ev not in ("picked", "withdrawn") or not actor:
            report.skipped_malformed.append(f"Invalid pick row at {pick_path}:{lineno}")
            continue
        if ev == "picked" and (not isinstance(row.get("reason"), str) or not isinstance(row.get("at"), str)):
            report.skipped_malformed.append(f"Incomplete pick row at {pick_path}:{lineno}")
            continue
        ok, cuuid = _resolve_issuer(session, iid, report, strict_companies=strict_companies, lei=lei)
        if not ok:
            continue
        ext_id = _content_hash("pick", row)
        existing_bilat = None
        if ev == "picked" and cuuid is not None:
            existing_bilat = session.scalar(
                select(StwTierAssignmentModel)
                .where(
                    StwTierAssignmentModel.company_uuid == cuuid,
                    StwTierAssignmentModel.tier == "bilateral",
                )
                .limit(1)
            )
        if existing_bilat is not None:
            meta = dict(existing_bilat.extension_metadata or {})
            if meta.get("bilateral_pick_ext_id") == ext_id:
                report.skipped_duplicates += 1
            else:
                meta["bilateral_pick_ext_id"] = ext_id
                if row.get("reason") and not existing_bilat.reason:
                    existing_bilat.reason = str(row.get("reason"))
                existing_bilat.extension_metadata = meta
                report.counts["bilateral_picks"] += 1
            continue
        stmt = (
            pg_insert(StwTierAssignmentModel)
            .values(
                assignment_id=new_id("pick"),
                source=IMPORT_SOURCE,
                external_id=ext_id,
                company_uuid=cuuid,
                legacy_issuer_id=iid,
                record_kind="bilateral_pick" if ev == "picked" else "bilateral_withdraw",
                tier="bilateral" if ev == "picked" else None,
                rule="manual",
                reason=str(row.get("reason") or ""),
                decided_by=actor,
                assigned_at=parse_ts(row.get("at") if isinstance(row.get("at"), str) else None),
                extension_metadata={"seq": seq},
            )
            .on_conflict_do_nothing(constraint="uq_stw_tier_assignments_source_external_id")
            .returning(StwTierAssignmentModel.assignment_id)
        )
        if session.scalar(stmt) is not None:
            report.counts["bilateral_picks"] += 1
        else:
            report.skipped_duplicates += 1


def _policy_dirs(root: Path) -> list[tuple[str, Path]]:
    scopes: list[tuple[str, Path]] = []
    if (root / "policies").is_dir():
        scopes.append(("house", root / "policies"))
    if (root / "clients").is_dir():
        for client_dir in sorted((root / "clients").iterdir()):
            if (client_dir / "policies").is_dir():
                scopes.append((f"client:{client_dir.name}", client_dir / "policies"))
    if (root / "themes").is_dir():
        for theme_dir in sorted((root / "themes").iterdir()):
            if (theme_dir / "policies").is_dir():
                scopes.append((f"theme:{theme_dir.name}", theme_dir / "policies"))
    return scopes


def _import_policy_versions_dir(
    session: Session,
    scope: str,
    policy_id: str,
    pol_dir: Path,
    report: StewardshipImportReport,
) -> None:
    files = sorted(pol_dir.glob("v*.json"), key=lambda p: int(p.stem[1:]) if p.stem[1:].isdigit() else -1)
    for ver_file in files:
        if not ver_file.stem[1:].isdigit():
            continue
        try:
            rec = json.loads(ver_file.read_text(encoding="utf-8"))
        except ValueError:
            report.skipped_malformed.append(f"Damaged policy file {ver_file}")
            continue
        if not isinstance(rec, dict) or not isinstance(rec.get("content"), dict):
            report.skipped_malformed.append(f"Invalid policy file {ver_file}")
            continue
        version = int(rec.get("version", int(ver_file.stem[1:])))
        actor = _valid_actor(rec.get("created_by") or "imported")
        if not actor:
            report.skipped_malformed.append(f"Invalid created_by in {ver_file}")
            continue
        content = rec["content"]
        stmt = (
            pg_insert(StwPolicyVersionModel)
            .values(
                policy_version_id=new_id("polv"),
                source=IMPORT_SOURCE,
                external_id=f"pol:{scope}:{policy_id}:v{version}",
                scope=scope,
                policy_id=policy_id,
                version=version,
                content=content,
                note=str(rec.get("note") or ""),
                rules_format=rec.get("rules_format"),
                activation_path=content.get("path"),
                saved_by=actor,
                saved_at=parse_ts(rec.get("created_at")),
                is_active=False,
                activation_history=[],
            )
            .on_conflict_do_nothing(constraint="uq_stw_policy_versions_scope_policy_ver")
            .returning(StwPolicyVersionModel.policy_version_id)
        )
        if session.scalar(stmt) is not None:
            report.counts["policy_versions"] += 1
        else:
            report.skipped_duplicates += 1


def _parse_policy_version_int(raw: object) -> int | None:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        digits = "".join(ch for ch in raw if ch.isdigit())
        if digits:
            return int(digits)
    return None


def _import_policy_activations(
    session: Session,
    scope: str,
    policy_id: str,
    act_path: Path,
    report: StewardshipImportReport,
) -> None:
    act_rows = _iter_jsonl(act_path, report)
    if not act_rows:
        return
    db_rows = list(
        session.scalars(
            select(StwPolicyVersionModel).where(
                StwPolicyVersionModel.scope == scope,
            )
        ).all()
    )
    by_key = {(r.policy_id, r.version): r for r in db_rows}
    existing_hashes = {e.get("_import_hash") for r in db_rows for e in (r.activation_history or []) if e.get("_import_hash")}
    max_seq = max((int(e.get("seq", 0)) for r in db_rows for e in (r.activation_history or [])), default=0)

    last_targets: dict[str, StwPolicyVersionModel] = {}
    for lineno, act in act_rows:
        eff_pid = str(act.get("policy_id") or policy_id)
        ver = _parse_policy_version_int(act.get("version"))
        approver = _valid_actor(act.get("approved_by") or act.get("activated_by"))
        at_raw = act.get("approved_at") or act.get("activated_at") or act.get("at")
        if ver is None or not approver or not isinstance(at_raw, str):
            report.skipped_malformed.append(f"Invalid activation at {act_path}:{lineno}")
            continue
        act_hash = _content_hash(f"act:{scope}:{eff_pid}", act)
        if act_hash in existing_hashes:
            report.skipped_duplicates += 1
            continue
        target = by_key.get((eff_pid, ver))
        if target is None:
            embedded_content = act.get("graph_json") if isinstance(act.get("graph_json"), dict) else (
                act.get("content") if isinstance(act.get("content"), dict) else None
            )
            if ver != 0 and embedded_content is None:
                report.skipped_malformed.append(f"Activation for missing version {ver} at {act_path}:{lineno}")
                continue
            saved_by = _valid_actor(act.get("saved_by") or act.get("created_by")) or "system"
            if saved_by.lower() == approver.lower():
                saved_by = "system"
            target = StwPolicyVersionModel(
                policy_version_id=new_id("polv"),
                source=IMPORT_SOURCE,
                external_id=f"pol:{scope}:{eff_pid}:v{ver}",
                scope=scope,
                policy_id=eff_pid,
                version=ver,
                content=embedded_content if embedded_content is not None else {},
                note=str(act.get("note") or ("Bundled draft" if ver == 0 else f"Imported {act.get('version')}")),
                saved_by=saved_by,
                saved_at=parse_ts(at_raw),
                is_active=False,
                activation_history=[],
            )
            session.add(target)
            by_key[(eff_pid, ver)] = target
            db_rows.append(target)
            report.counts["policy_versions"] += 1

        own_edit = scope.startswith("theme:") and act.get("path") == "owner_edit"
        if ver > 0 and not own_edit and target.saved_by.strip().lower() == approver.lower():
            report.skipped_malformed.append(f"Four-eyes violation at {act_path}:{lineno}")
            continue
        max_seq += 1
        entry = {
            "version": ver,
            "approved_by": approver,
            "approved_at": fmt_ts(parse_ts(at_raw)),
            "seq": max_seq,
            "_import_hash": act_hash,
        }
        if "path" in act:
            entry["path"] = act["path"]
        if own_edit:
            target.activation_path = "owner_edit"
        target.activated_by = approver
        target.activated_at = parse_ts(at_raw)
        target.activation_history = [*(target.activation_history or []), entry]
        existing_hashes.add(act_hash)
        last_targets[eff_pid] = target
        report.counts["policy_activations"] += 1

    for eff_pid, last_target in last_targets.items():
        for r in db_rows:
            if r.policy_id == eff_pid:
                r.is_active = r is last_target


def _import_policies(session: Session, root: Path, report: StewardshipImportReport) -> None:
    for scope, policies_root in _policy_dirs(root):
        for pol_dir in sorted(p for p in policies_root.iterdir() if p.is_dir()):
            _import_policy_versions_dir(session, scope, pol_dir.name, pol_dir, report)
            _import_policy_activations(session, scope, pol_dir.name, pol_dir / "activations.jsonl", report)


def _import_notes(
    session: Session,
    root: Path,
    report: StewardshipImportReport,
    *,
    strict_companies: bool,
) -> None:
    path = root / "notes" / "notes.jsonl"
    for seq, (lineno, row) in enumerate(_iter_jsonl(path, report), 1):
        cid, lei = _row_issuer_and_lei(row)
        txt = row.get("text") or row.get("body") or row.get("note")
        actor = _valid_actor(row.get("by") or row.get("author") or row.get("author_id"))
        at_raw = row.get("at") or row.get("created_at")
        if not cid or not isinstance(txt, str) or not txt.strip() or not actor or not isinstance(at_raw, str):
            report.skipped_malformed.append(f"Invalid note at {path}:{lineno}")
            continue
        cleaned = txt.strip()[:2000]
        ok, cuuid = _resolve_issuer(session, cid, report, strict_companies=strict_companies, lei=lei)
        if not ok:
            continue
        ext_id = _content_hash("note", row)
        nid = row.get("note_id") if isinstance(row.get("note_id"), str) and row["note_id"].strip() else new_id("note")
        # Avoid PK collision if same note_id already exists
        if session.get(StwNoteModel, nid) is not None:
            report.skipped_duplicates += 1
            continue
        stmt = (
            pg_insert(StwNoteModel)
            .values(
                note_id=nid,
                source=IMPORT_SOURCE,
                external_id=ext_id,
                company_uuid=cuuid,
                legacy_company_id=cid,
                text=cleaned,
                author_id=actor,
                scope=str(row.get("scope") or "house"),
                created_at=parse_ts(at_raw),
                extension_metadata={"seq": seq},
            )
            .on_conflict_do_nothing(constraint="uq_stw_notes_source_external_id")
            .returning(StwNoteModel.note_id)
        )
        if session.scalar(stmt) is not None:
            report.counts["notes"] += 1
        else:
            report.skipped_duplicates += 1


def _import_trigger_run(
    session: Session,
    path: Path,
    lineno: int,
    row: dict,
    row_hash: str,
    ts: datetime,
    at_iso: str | None,
    by_id: dict[str, StwTriggerModel],
    db_rows: list[StwTriggerModel],
    runs: dict[str, set[str]],
    report: StewardshipImportReport,
    *,
    strict_companies: bool,
) -> None:
    month, triggers = row.get("month"), row.get("triggers")
    if not isinstance(month, str) or not isinstance(triggers, list):
        report.skipped_malformed.append(f"Invalid trigger run at {path}:{lineno}")
        return
    earlier = [m for m in runs if m < month]
    prev = runs[max(earlier)] if earlier else set()
    seen_this_month = set(runs.get(month, ()))
    for t in triggers:
        if not isinstance(t, dict) or not t.get("issuer_id") or not t.get("rule"):
            report.skipped_malformed.append(f"Invalid trigger item at {path}:{lineno}")
            continue
        ok, cuuid = _resolve_issuer(session, str(t["issuer_id"]), report, strict_companies=strict_companies)
        if not ok:
            continue
        tid = trigger_id_for(str(t["issuer_id"]), str(t["rule"]))
        ev_entry = {"event": "run", "month": month, "at": at_iso, "trigger": dict(t), "_import_hash": row_hash}
        existing = by_id.get(tid)
        if existing is None:
            model = StwTriggerModel(
                trigger_id=tid,
                source="stewardship",
                external_id=tid,
                company_uuid=cuuid,
                legacy_issuer_id=str(t["issuer_id"]),
                company_name=str(t.get("company") or ""),
                sector=t.get("sector"),
                trigger_type=str(t.get("type") or "monitoring"),
                theme=str(t.get("theme") or "general"),
                severity=str(t.get("severity") or "medium"),
                rule=str(t["rule"]),
                reason=str(t.get("reason") or ""),
                status="open",
                first_seen_month=month,
                last_seen_month=month,
                is_new=False,
                demo=bool(t.get("demo")),
                raw_payload=dict(t),
                event_history=[ev_entry],
                created_at=ts,
                updated_at=ts,
            )
            session.add(model)
            by_id[tid] = model
            db_rows.append(model)
            report.counts["triggers"] += 1
        else:
            if tid not in prev and tid not in seen_this_month:
                existing.status = "open"
            existing.demo = bool(t.get("demo"))
            existing.last_seen_month = month
            existing.raw_payload = dict(t)
            existing.event_history = [*(existing.event_history or []), ev_entry]
            existing.updated_at = ts
        runs.setdefault(month, set()).add(tid)
        seen_this_month.add(tid)


def _import_trigger_standards(
    session: Session,
    path: Path,
    lineno: int,
    row: dict,
    row_hash: str,
    ts: datetime,
    at_iso: str | None,
    by_id: dict[str, StwTriggerModel],
    db_rows: list[StwTriggerModel],
    report: StewardshipImportReport,
    *,
    strict_companies: bool,
) -> None:
    checked_at = str(row.get("checked_at") or at_iso or "")
    triggers = row.get("triggers")
    if not isinstance(triggers, list):
        report.skipped_malformed.append(f"Invalid standards trigger at {path}:{lineno}")
        return
    for t in triggers:
        if not isinstance(t, dict) or not t.get("issuer_id") or not t.get("rule"):
            continue
        ok, cuuid = _resolve_issuer(session, str(t["issuer_id"]), report, strict_companies=strict_companies)
        if not ok:
            continue
        tid = trigger_id_for(str(t["issuer_id"]), str(t["rule"]))
        ev_entry = {
            "event": "standards",
            "dossier_id": row.get("dossier_id"),
            "checked_at": checked_at,
            "at": at_iso,
            "trigger": dict(t),
            "_import_hash": row_hash,
        }
        existing = by_id.get(tid)
        if existing is None:
            model = StwTriggerModel(
                trigger_id=tid,
                source="stewardship",
                external_id=tid,
                company_uuid=cuuid,
                legacy_issuer_id=str(t["issuer_id"]),
                company_name=str(t.get("company") or ""),
                sector=t.get("sector"),
                trigger_type=str(t.get("type") or "standards"),
                theme=str(t.get("theme") or "general"),
                severity=str(t.get("severity") or "medium"),
                rule=str(t["rule"]),
                reason=str(t.get("reason") or ""),
                status="open",
                first_seen_month=checked_at[:7],
                last_seen_month=None,
                is_new=False,
                demo=False,
                raw_payload=dict(t),
                event_history=[ev_entry],
                created_at=ts,
                updated_at=ts,
            )
            session.add(model)
            by_id[tid] = model
            db_rows.append(model)
            report.counts["triggers"] += 1
        else:
            existing.raw_payload = dict(t)
            existing.event_history = [*(existing.event_history or []), ev_entry]
            existing.updated_at = ts


def _import_trigger_transition(
    path: Path,
    lineno: int,
    row: dict,
    row_hash: str,
    ts: datetime,
    at_iso: str | None,
    by_id: dict[str, StwTriggerModel],
    report: StewardshipImportReport,
) -> None:
    tid, status, actor = row.get("trigger_id"), row.get("status"), _valid_actor(row.get("decided_by") or "imported")
    if not isinstance(tid, str) or status not in ("open", "acknowledged", "resolved") or not actor:
        report.skipped_malformed.append(f"Invalid trigger transition at {path}:{lineno}")
        return
    target = by_id.get(tid)
    if target is None:
        return
    target.status = status
    target.decided_by = actor
    target.decision_reason = str(row.get("reason") or "")
    target.decided_at = ts
    target.updated_at = ts
    target.event_history = [
        *(target.event_history or []),
        {
            "event": "transition",
            "trigger_id": tid,
            "status": status,
            "decided_by": actor,
            "reason": str(row.get("reason") or ""),
            "at": at_iso,
            "_import_hash": row_hash,
        },
    ]


def _import_triggers(
    session: Session,
    root: Path,
    report: StewardshipImportReport,
    *,
    strict_companies: bool,
) -> None:
    path = root / "triggers" / "events.jsonl"
    raw_rows = _iter_jsonl(path, report)
    if not raw_rows:
        return
    db_rows = list(session.scalars(select(StwTriggerModel)).all())
    by_id = {r.trigger_id: r for r in db_rows}
    seen_hashes = {ev.get("_import_hash") for r in db_rows for ev in (r.event_history or []) if ev.get("_import_hash")}
    runs = PostgresTriggerStore._runs_by_month(db_rows)

    for lineno, row in raw_rows:
        ev_kind = row.get("event")
        ts = parse_ts(row.get("at") if isinstance(row.get("at"), str) else None)
        at_iso = fmt_ts(ts)
        row_hash = _content_hash("trig", row)
        if row_hash in seen_hashes:
            report.skipped_duplicates += 1
            continue
        if ev_kind == "run":
            _import_trigger_run(session, path, lineno, row, row_hash, ts, at_iso, by_id, db_rows, runs, report, strict_companies=strict_companies)
        elif ev_kind == "standards":
            _import_trigger_standards(session, path, lineno, row, row_hash, ts, at_iso, by_id, db_rows, report, strict_companies=strict_companies)
        elif ev_kind == "transition":
            _import_trigger_transition(path, lineno, row, row_hash, ts, at_iso, by_id, report)
        elif ev_kind is None and (row.get("trigger_id") or row.get("kind")):
            iid, lei = _row_issuer_and_lei(row)
            if not iid:
                report.skipped_malformed.append(f"Missing issuer on trigger at {path}:{lineno}")
                continue
            ok, cuuid = _resolve_issuer(session, iid, report, strict_companies=strict_companies, lei=lei)
            if not ok:
                continue
            tid = str(row.get("trigger_id") or trigger_id_for(iid, str(row.get("kind") or "monitoring")))
            sev = str(row.get("severity") or "medium").lower()
            sev = sev if sev in ("low", "medium", "high") else "medium"
            status = str(row.get("status") or "open").lower()
            status = status if status in ("open", "acknowledged", "resolved") else "open"
            ev_entry = {"event": "direct", "at": at_iso, "trigger": dict(row), "_import_hash": row_hash}
            existing = by_id.get(tid)
            if existing is None:
                model = StwTriggerModel(
                    trigger_id=tid,
                    source=IMPORT_SOURCE,
                    external_id=row_hash,
                    company_uuid=cuuid,
                    legacy_issuer_id=iid,
                    company_name=str(row.get("company_name") or row.get("issuer_name") or ""),
                    trigger_type=str(row.get("kind") or row.get("trigger_type") or "monitoring"),
                    theme=str(row.get("theme") or "general"),
                    severity=sev,
                    rule=str(row.get("rule") or row.get("kind") or ""),
                    reason=str(row.get("reason") or json.dumps(row.get("detail") or "")),
                    status=status,
                    first_seen_month=(at_iso or "")[:7] or None,
                    last_seen_month=(at_iso or "")[:7] or None,
                    is_new=False,
                    demo=False,
                    raw_payload=dict(row),
                    event_history=[ev_entry],
                    created_at=ts,
                    updated_at=ts,
                )
                session.add(model)
                by_id[tid] = model
                db_rows.append(model)
                report.counts["triggers"] += 1
            else:
                existing.status = status
                existing.event_history = [*(existing.event_history or []), ev_entry]
                existing.updated_at = ts
        else:
            report.skipped_malformed.append(f"Unknown trigger event {ev_kind!r} at {path}:{lineno}")
            continue
        seen_hashes.add(row_hash)

    PostgresTriggerStore._recompute_is_new(db_rows)


def _import_canonical_selection_row(
    session: Session,
    e: dict,
    *,
    cycle: str,
    scope: str,
    seq: int,
    jsonl_path: Path,
    lineno: int,
    report: StewardshipImportReport,
    strict_companies: bool,
) -> None:
    iid, lei = _row_issuer_and_lei(e)
    actor = _valid_actor(e.get("analyst_id") or e.get("by"))
    at_raw = e.get("at") or e.get("created_at")
    if not iid or not actor:
        report.skipped_malformed.append(f"Invalid canonical selection row at {jsonl_path}:{lineno}")
        return
    ok, cuuid = _resolve_issuer(session, iid, report, strict_companies=strict_companies, lei=lei)
    if not ok:
        return
    ext_id = _content_hash(f"sel:{cycle}:{scope}", e)
    rid = str(e.get("review_id") or new_id("sel"))
    if session.get(StwSelectionReviewModel, rid) is not None:
        report.skipped_duplicates += 1
        return
    ratified_by = _valid_actor(e.get("ratified_by"))
    stmt = (
        pg_insert(StwSelectionReviewModel)
        .values(
            review_id=rid,
            source=IMPORT_SOURCE,
            external_id=ext_id,
            company_uuid=cuuid,
            legacy_issuer_id=iid,
            cycle=cycle,
            scope=scope,
            review_type=str(e.get("review_type") or "initial_inclusion"),
            exposure_eur_snapshot=Decimal(str(e.get("exposure_eur_snapshot") or 0)),
            policy_version=str(e.get("policy_version") or "v0"),
            gorules_recommendation=e.get("gorules_recommendation") if isinstance(e.get("gorules_recommendation"), dict) else {},
            proposed_tier=str(e.get("proposed_tier") or "bilateral").lower(),
            interaction_class=str(e.get("interaction_class") or "Engagement"),
            coalition_role=str(e.get("coalition_role") or "N/A (Individual)"),
            rationale_memo=str(e.get("rationale_memo") or ""),
            analyst_id=actor,
            four_eyes_required=bool(e.get("four_eyes_required", False)),
            ratified_by=ratified_by,
            ratified_at=parse_ts(at_raw) if ratified_by else None,
            review_status=str(e.get("review_status") or "Staged"),
            created_at=parse_ts(at_raw if isinstance(at_raw, str) else None),
            extension_metadata={"seq": seq},
        )
        .on_conflict_do_nothing(constraint="uq_stw_selection_reviews_source_external_id")
        .returning(StwSelectionReviewModel.review_id)
    )
    if session.scalar(stmt) is not None:
        report.counts["selection_rows"] += 1
    else:
        report.skipped_duplicates += 1


def _import_selection(
    session: Session,
    root: Path,
    report: StewardshipImportReport,
    *,
    strict_companies: bool,
) -> None:
    sel_root = root / "selection"
    if not sel_root.is_dir():
        return
    for cycle_dir in sorted(p for p in sel_root.iterdir() if p.is_dir()):
        cycle = cycle_dir.name
        for jsonl_path in sorted(cycle_dir.glob("*.jsonl")):
            kind, _, ref = jsonl_path.stem.partition("__")
            scope = f"{kind}:{unquote(ref)}" if ref else kind
            folded: dict[str, dict] = {}
            for seq, (lineno, e) in enumerate(_iter_jsonl(jsonl_path, report), 1):
                ev = e.get("event")
                if ev is None and (e.get("review_id") or e.get("analyst_id")):
                    _import_canonical_selection_row(
                        session,
                        e,
                        cycle=cycle,
                        scope=scope,
                        seq=seq,
                        jsonl_path=jsonl_path,
                        lineno=lineno,
                        report=report,
                        strict_companies=strict_companies,
                    )
                    continue

                iid, lei = _row_issuer_and_lei(e)
                actor = _valid_actor(e.get("by"))
                at_raw = e.get("at")
                wver = e.get("weights_version")
                if (
                    ev not in ("added", "removed", "confirmed")
                    or not iid
                    or not actor
                    or not isinstance(at_raw, str)
                    or not isinstance(wver, int)
                ):
                    report.skipped_malformed.append(f"Invalid selection event at {jsonl_path}:{lineno}")
                    continue
                if ev == "added" and iid not in folded:
                    folded[iid] = {
                        "issuer_id": iid,
                        "lei": lei,
                        "company": e.get("company") if isinstance(e.get("company"), str) else iid,
                        "status": "Staged",
                        "analyst_id": actor,
                        "created_at": parse_ts(at_raw),
                        "ratified_by": None,
                        "ratified_at": None,
                        "weights_version": wver,
                        "seq": seq,
                    }
                elif ev == "removed" and folded.get(iid, {}).get("status") != "Ratified":
                    folded.pop(iid, None)
                elif ev == "confirmed" and iid in folded:
                    folded[iid].update(status="Ratified", ratified_by=actor, ratified_at=parse_ts(at_raw))

            for iid, row in folded.items():
                ok, cuuid = _resolve_issuer(session, iid, report, strict_companies=strict_companies, lei=row.get("lei"))
                if not ok:
                    continue
                ext_id = f"sel:{cycle}:{scope}:{iid}"
                existing = session.scalar(
                    select(StwSelectionReviewModel).where(
                        StwSelectionReviewModel.source == IMPORT_SOURCE,
                        StwSelectionReviewModel.external_id == ext_id,
                    )
                )
                if existing is not None:
                    # Support incremental confirmation appended after initial import
                    if existing.review_status != "Ratified" and row["status"] == "Ratified":
                        existing.review_status = "Ratified"
                        existing.ratified_by = row["ratified_by"]
                        existing.ratified_at = row["ratified_at"]
                        report.counts["selection_rows"] += 1
                    else:
                        report.skipped_duplicates += 1
                    continue
                session.add(
                    StwSelectionReviewModel(
                        review_id=new_id("sel"),
                        source=IMPORT_SOURCE,
                        external_id=ext_id,
                        company_uuid=cuuid,
                        legacy_issuer_id=iid,
                        cycle=cycle,
                        scope=scope,
                        review_type="initial_inclusion",
                        exposure_eur_snapshot=Decimal("0.00"),
                        policy_version=f"v{row['weights_version']}",
                        weights_version=row["weights_version"],
                        analyst_id=row["analyst_id"],
                        four_eyes_required=False,
                        ratified_by=row["ratified_by"],
                        ratified_at=row["ratified_at"],
                        review_status=row["status"],
                        created_at=row["created_at"],
                        extension_metadata={"company": row["company"], "seq": row["seq"]},
                    )
                )
                report.counts["selection_rows"] += 1


def _import_flat_tiers(session: Session, root: Path, report: StewardshipImportReport, *, strict_companies: bool) -> None:
    allowed = {"bilateral", "letter", "monitor", "thematic_collaborative", "priority_bilateral", "scaled_baseline", "systemic"}
    for fname in ("tiers.jsonl",):
        path = root / fname
        for seq, (lineno, row) in enumerate(_iter_jsonl(path, report), 1):
            iid = row.get("issuer_id") or row.get("company_id") or row.get("lei")
            tier_raw = row.get("tier") or row.get("coverage_tier")
            tier = tier_raw.strip().lower() if isinstance(tier_raw, str) else None
            actor = _valid_actor(row.get("confirmed_by") or row.get("decided_by") or row.get("actor") or row.get("by") or "imported")
            if not isinstance(iid, str) or not actor or (tier is not None and tier not in allowed):
                report.skipped_malformed.append(f"Invalid flat tier row at {path}:{lineno}")
                continue
            ok, cuuid = _resolve_issuer(session, iid, report, strict_companies=strict_companies)
            if not ok:
                continue
            at_raw = row.get("assigned_at") or row.get("at") or row.get("created_at") or row.get("timestamp")
            ext_id = _content_hash("flat_tier", row)
            stmt = (
                pg_insert(StwTierAssignmentModel)
                .values(
                    assignment_id=new_id("tier"),
                    source=IMPORT_SOURCE,
                    external_id=ext_id,
                    company_uuid=cuuid,
                    legacy_issuer_id=iid,
                    company_name=row.get("name") or row.get("issuer_name"),
                    record_kind="assignment",
                    tier=tier,
                    rule=row.get("rule"),
                    reason=str(row.get("reason") or ""),
                    inputs_json=row.get("inputs") if isinstance(row.get("inputs"), dict) else {},
                    decided_by=actor,
                    assigned_at=parse_ts(at_raw if isinstance(at_raw, str) else None),
                    extension_metadata={"seq": seq},
                )
                .on_conflict_do_nothing(constraint="uq_stw_tier_assignments_source_external_id")
                .returning(StwTierAssignmentModel.assignment_id)
            )
            if session.scalar(stmt) is not None:
                report.counts["tier_assignments"] += 1
            else:
                report.skipped_duplicates += 1


def _import_flat_policies(session: Session, root: Path, report: StewardshipImportReport) -> None:
    path = root / "policies.jsonl"
    for lineno, row in _iter_jsonl(path, report):
        policy_id = row.get("policy_id") or row.get("id") or "coverage_rules"
        scope = str(row.get("scope") or "house")
        raw_ver = row.get("version", 1)
        if isinstance(raw_ver, str):
            digits = "".join(ch for ch in raw_ver if ch.isdigit())
            version = int(digits) if digits else 1
        elif isinstance(raw_ver, int):
            version = max(0, raw_ver)
        else:
            version = 1
        actor = _valid_actor(row.get("saved_by") or row.get("created_by") or row.get("actor") or "imported")
        if not isinstance(policy_id, str) or not actor:
            report.skipped_malformed.append(f"Invalid flat policy row at {path}:{lineno}")
            continue
        content = row.get("content") or row.get("graph") or row.get("graph_json") or {}
        if not isinstance(content, dict):
            content = {}
        stmt = (
            pg_insert(StwPolicyVersionModel)
            .values(
                policy_version_id=new_id("polv"),
                source=IMPORT_SOURCE,
                external_id=_content_hash(f"flat_pol:{scope}:{policy_id}:{version}", row),
                scope=scope,
                policy_id=policy_id,
                version=version,
                content=content,
                note=str(row.get("note") or ""),
                saved_by=actor,
                saved_at=parse_ts(row.get("saved_at") or row.get("created_at") or row.get("at")),
                is_active=bool(row.get("is_active", False)),
                activation_history=[],
            )
            .on_conflict_do_nothing(constraint="uq_stw_policy_versions_scope_policy_ver")
            .returning(StwPolicyVersionModel.policy_version_id)
        )
        if session.scalar(stmt) is not None:
            report.counts["policy_versions"] += 1
        else:
            report.skipped_duplicates += 1


def _import_flat_triggers(
    session: Session, root: Path, report: StewardshipImportReport, *, strict_companies: bool
) -> None:
    trig_path = root / "triggers.jsonl"
    for _lineno, row in _iter_jsonl(trig_path, report):
        iid = row.get("issuer_id") or row.get("company_id") or row.get("lei") or "unknown"
        sev = str(row.get("severity") or "medium").lower()
        sev = sev if sev in ("low", "medium", "high") else "medium"
        status = str(row.get("status") or "open").lower()
        status = status if status in ("open", "acknowledged", "resolved") else "open"
        ok, cuuid = _resolve_issuer(session, str(iid), report, strict_companies=strict_companies)
        if not ok:
            continue
        ext_id = _content_hash("flat_trig", row)
        stmt = (
            pg_insert(StwTriggerModel)
            .values(
                trigger_id=new_id("trg"),
                source=IMPORT_SOURCE,
                external_id=ext_id,
                company_uuid=cuuid,
                legacy_issuer_id=str(iid),
                company_name=row.get("company_name") or row.get("issuer_name"),
                trigger_type=str(row.get("trigger_type") or row.get("type") or "monitoring_rule"),
                theme=str(row.get("theme") or "climate_mitigation"),
                severity=sev,
                rule=str(row.get("rule") or ""),
                reason=str(row.get("reason") or row.get("summary") or ""),
                status=status,
                raw_payload=row,
            )
            .on_conflict_do_nothing(constraint="uq_stw_triggers_source_external_id")
            .returning(StwTriggerModel.trigger_id)
        )
        if session.scalar(stmt) is not None:
            report.counts["triggers"] += 1
        else:
            report.skipped_duplicates += 1


def _import_flat_notes_triggers_selection(
    session: Session, root: Path, report: StewardshipImportReport, *, strict_companies: bool
) -> None:
    # Flat notes.jsonl
    notes_path = root / "notes.jsonl"
    for lineno, row in _iter_jsonl(notes_path, report):
        iid = row.get("issuer_id") or row.get("company_id") or row.get("lei") or "unknown"
        txt = row.get("text") or row.get("note") or row.get("body")
        actor = _valid_actor(row.get("author_id") or row.get("author") or row.get("by") or "imported")
        if not isinstance(txt, str) or not txt.strip() or not actor:
            report.skipped_malformed.append(f"Invalid flat note at {notes_path}:{lineno}")
            continue
        ok, cuuid = _resolve_issuer(session, str(iid), report, strict_companies=strict_companies)
        if not ok:
            continue
        ext_id = _content_hash("flat_note", row)
        stmt = (
            pg_insert(StwNoteModel)
            .values(
                note_id=new_id("note"),
                source=IMPORT_SOURCE,
                external_id=ext_id,
                company_uuid=cuuid,
                legacy_issuer_id=str(iid),
                text=txt.strip()[:2000],
                author_id=actor,
                author_name=str(row.get("author_name") or actor),
                created_at=parse_ts(row.get("created_at") or row.get("at")),
            )
            .on_conflict_do_nothing(constraint="uq_stw_notes_source_external_id")
            .returning(StwNoteModel.note_id)
        )
        if session.scalar(stmt) is not None:
            report.counts["notes"] += 1
        else:
            report.skipped_duplicates += 1

    # Flat triggers.jsonl
    _import_flat_triggers(session, root, report, strict_companies=strict_companies)

    # Flat worklist.jsonl / selection.jsonl
    for fname in ("worklist.jsonl", "selection.jsonl"):
        sel_path = root / fname
        for lineno, row in _iter_jsonl(sel_path, report):
            iid = row.get("issuer_id") or row.get("company_id") or row.get("lei")
            actor = _valid_actor(row.get("analyst_id") or row.get("by") or row.get("actor") or "imported")
            if not isinstance(iid, str) or not actor:
                report.skipped_malformed.append(f"Invalid flat selection row at {sel_path}:{lineno}")
                continue
            ok, cuuid = _resolve_issuer(session, iid, report, strict_companies=strict_companies)
            if not ok:
                continue
            ext_id = _content_hash("flat_sel", row)
            stmt = (
                pg_insert(StwSelectionReviewModel)
                .values(
                    review_id=new_id("sel"),
                    source=IMPORT_SOURCE,
                    external_id=ext_id,
                    company_uuid=cuuid,
                    legacy_issuer_id=iid,
                    cycle=str(row.get("cycle") or "2026Q1"),
                    scope=str(row.get("scope") or "house"),
                    review_type="initial_inclusion",
                    exposure_eur_snapshot=Decimal(str(row.get("exposure_eur") or 0)),
                    policy_version=str(row.get("policy_version") or "v0"),
                    proposed_tier=str(row.get("tier") or row.get("proposed_tier") or "bilateral").lower(),
                    interaction_class="Engagement",
                    coalition_role="N/A (Individual)",
                    rationale_memo=str(row.get("reason") or row.get("rationale_memo") or "Imported legacy selection"),
                    analyst_id=actor,
                    four_eyes_required=False,
                    review_status="Staged",
                    created_at=parse_ts(row.get("at") or row.get("created_at")),
                )
                .on_conflict_do_nothing(constraint="uq_stw_selection_reviews_source_external_id")
                .returning(StwSelectionReviewModel.review_id)
            )
            if session.scalar(stmt) is not None:
                report.counts["selection_rows"] += 1
            else:
                report.skipped_duplicates += 1

    # Flat programmes.jsonl
    prog_path = root / "programmes.jsonl"
    ensure_builtin_programmes(session)
    for lineno, row in _iter_jsonl(prog_path, report):
        pid = row.get("programme_id") or programme_id_from_name(str(row.get("name") or row.get("label") or ""))
        if not pid:
            report.skipped_malformed.append(f"Invalid flat programme row at {prog_path}:{lineno}")
            continue
        stmt = (
            pg_insert(StwProgrammeModel)
            .values(
                programme_id=str(pid),
                label=str(row.get("label") or row.get("name") or pid),
                description=str(row.get("description") or ""),
                fir_theme=row.get("fir_theme"),
                built_in=False,
                active=bool(row.get("active", True)),
            )
            .on_conflict_do_nothing(index_elements=["programme_id"])
            .returning(StwProgrammeModel.programme_id)
        )
        if session.scalar(stmt) is not None:
            report.counts["programmes"] += 1
        else:
            report.skipped_duplicates += 1


def import_stewardship_jsonl(
    dsn: str,
    streams_root: Path,
    *,
    dry_run: bool = False,
    strict_companies: bool = False,
) -> StewardshipImportReport:
    """Idempotently import all 6 legacy stewardship JSONL/JSON stores from ``streams_root`` into Postgres."""
    report = StewardshipImportReport(dry_run=dry_run)
    with Session(engine(dsn)) as session:
        tx = session.begin()
        try:
            _import_programmes(session, streams_root, report, strict_companies=strict_companies)
            _import_tiers(session, streams_root, report, strict_companies=strict_companies)
            _import_policies(session, streams_root, report)
            _import_notes(session, streams_root, report, strict_companies=strict_companies)
            _import_triggers(session, streams_root, report, strict_companies=strict_companies)
            _import_selection(session, streams_root, report, strict_companies=strict_companies)
            _import_flat_tiers(session, streams_root, report, strict_companies=strict_companies)
            _import_flat_policies(session, streams_root, report)
            _import_flat_notes_triggers_selection(session, streams_root, report, strict_companies=strict_companies)
            if dry_run:
                tx.rollback()
            else:
                tx.commit()
        except Exception:
            tx.rollback()
            raise
    return report
