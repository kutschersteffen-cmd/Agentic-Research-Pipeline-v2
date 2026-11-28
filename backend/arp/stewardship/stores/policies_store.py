"""Postgres repository for versioned stewardship policies (``stw_policy_versions``)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.session import transaction
from arp.schemas.common import new_id
from arp.stewardship.stores._common import (
    advisory_lock,
    check_actor_not_model,
    fmt_ts,
    parse_ts,
    resolve_dsn,
)
from arp.storage.stewardship_models import StwPolicyVersionModel

ESCALATION_RULES_FORMAT = "three_tiers_6_steps"


class PostgresPolicyStore:
    """Postgres-backed store for versioned policies with Four-Eyes activation."""

    def __init__(
        self,
        *,
        scope: str = "house",
        client: bool = False,
        theme: bool = False,
        spec_resolver: Callable[[str, str], Callable],
        component_ids_fn: Callable[[], list[str]],
        dsn: str | None = None,
    ) -> None:
        self.scope = scope
        self.client = client
        self.theme = theme
        self._spec = spec_resolver
        self._component_ids = component_ids_fn
        self._dsn = dsn

    @property
    def dsn(self) -> str:
        return resolve_dsn(self._dsn)

    def _rows(self, session: Session, policy_id: str) -> list[StwPolicyVersionModel]:
        return list(
            session.scalars(
                select(StwPolicyVersionModel)
                .where(StwPolicyVersionModel.scope == self.scope, StwPolicyVersionModel.policy_id == policy_id)
                .order_by(StwPolicyVersionModel.version.asc())
            ).all()
        )

    def _v0_meta(self) -> dict:
        note = "Same as the house" if self.client else "Bundled draft"
        return {"version": 0, "note": note, "created_by": "system", "created_at": None}

    def versions(self, policy_id: str) -> list[dict]:
        self._spec(policy_id, "default")
        metas = [self._v0_meta()]
        with transaction(self.dsn) as session:
            for row in self._rows(session, policy_id):
                if row.version == 0:
                    continue
                meta = {
                    "version": row.version,
                    "note": row.note,
                    "created_by": row.saved_by,
                    "created_at": fmt_ts(row.saved_at),
                }
                if row.rules_format is not None:
                    meta["rules_format"] = row.rules_format
                metas.append(meta)
        return metas

    def content(self, policy_id: str, version: int) -> dict:
        if version == 0:
            return self._spec(policy_id, "default")()
        self._spec(policy_id, "default")
        with transaction(self.dsn) as session:
            row = session.scalar(
                select(StwPolicyVersionModel).where(
                    StwPolicyVersionModel.scope == self.scope,
                    StwPolicyVersionModel.policy_id == policy_id,
                    StwPolicyVersionModel.version == version,
                )
            )
            if row is None:
                raise KeyError(f"{policy_id} v{version}")
            content = dict(row.content)
        if policy_id == "priority_weights":
            have = {c["id"] for c in content["components"]}
            content = {
                **content,
                "components": [*content["components"], *({"id": i, "weight": 0} for i in self._component_ids() if i not in have)],
            }
        return content

    def activations(self, policy_id: str) -> list[dict]:
        self._spec(policy_id, "default")
        with transaction(self.dsn) as session:
            entries: list[tuple[int, str, dict]] = []
            for row in self._rows(session, policy_id):
                for entry in row.activation_history or []:
                    seq = int(entry.get("seq", 0))
                    at = str(entry.get("approved_at") or "")
                    clean = {k: v for k, v in entry.items() if k != "seq"}
                    entries.append((seq, at, clean))
            entries.sort(key=lambda item: (item[0], item[1]))
            return [item[2] for item in entries]

    def retired(self, policy_id: str, version: int) -> bool:
        if policy_id != "escalation_rules" or version == 0:
            return False
        meta = next((v for v in self.versions(policy_id) if v["version"] == version), None)
        if meta is None:
            raise KeyError(f"{policy_id} v{version}")
        return meta.get("rules_format") != ESCALATION_RULES_FORMAT

    def active_version(self, policy_id: str) -> int:
        log = self.activations(policy_id)
        version = log[-1]["version"] if log else 0
        return 0 if self.retired(policy_id, version) else version

    def active(self, policy_id: str) -> dict:
        return self.content(policy_id, self.active_version(policy_id))

    def save(
        self,
        policy_id: str,
        content: dict,
        note: str,
        created_by: str,
        sample: dict,
        *,
        saved_at: datetime | None = None,
        rules_format: str | None = None,
        source: str = "app",
        external_id: str | None = None,
    ) -> int:
        actor = check_actor_not_model(created_by, error_msg="A policy version needs created_by")
        self._spec(policy_id, "validate")(content, sample)
        with transaction(self.dsn) as session:
            advisory_lock(session, f"stw_policy_versions:{self.scope}:{policy_id}")
            rows = self._rows(session, policy_id)
            version = max((r.version for r in rows), default=0) + 1
            stored_content = {**content, "version": f"v{version}"} if "policy_id" in content else dict(content)
            fmt = rules_format if rules_format is not None else (ESCALATION_RULES_FORMAT if policy_id == "escalation_rules" else None)
            session.add(
                StwPolicyVersionModel(
                    policy_version_id=new_id("polv"),
                    source=source,
                    external_id=external_id,
                    scope=self.scope,
                    policy_id=policy_id,
                    version=version,
                    content=stored_content,
                    note=note,
                    rules_format=fmt,
                    activation_path=stored_content.get("path"),
                    saved_by=actor,
                    saved_at=parse_ts(saved_at),
                    is_active=False,
                    activation_history=[],
                )
            )
            return version

    def activate(
        self,
        policy_id: str,
        version: int,
        approved_by: str,
        *,
        approved_at: datetime | None = None,
    ) -> dict:
        actor = check_actor_not_model(approved_by, error_msg="Activating a policy version needs approved_by")
        content = self.content(policy_id, version)
        if self.retired(policy_id, version):
            raise ValueError(f"Version {version} was written for the old tiers or ladder; save a new version")

        ts = parse_ts(approved_at)
        ts_iso = fmt_ts(ts)
        with transaction(self.dsn) as session:
            advisory_lock(session, f"stw_policy_versions:{self.scope}:{policy_id}")
            rows = self._rows(session, policy_id)
            by_ver = {r.version: r for r in rows}
            target = by_ver.get(version)
            if target is None:
                if version != 0:
                    raise KeyError(f"{policy_id} v{version}")
                target = StwPolicyVersionModel(
                    policy_version_id=new_id("polv"),
                    source="app",
                    scope=self.scope,
                    policy_id=policy_id,
                    version=0,
                    content=content,
                    note=self._v0_meta()["note"],
                    rules_format=ESCALATION_RULES_FORMAT if policy_id == "escalation_rules" else None,
                    activation_path=content.get("path"),
                    saved_by="system",
                    saved_at=datetime.now(UTC),
                    is_active=False,
                    activation_history=[],
                )
                session.add(target)
                rows.append(target)

            own_edit = self.theme and content.get("path") == "owner_edit"
            if version > 0 and not own_edit and target.saved_by.strip().lower() == actor.lower():
                raise ValueError("Four-eyes rule: a version must be activated by someone other than the person who saved it")

            max_seq = max(
                (int(e.get("seq", 0)) for r in rows for e in (r.activation_history or [])),
                default=0,
            )
            entry = {"version": version, "approved_by": actor, "approved_at": ts_iso, "seq": max_seq + 1}
            if "path" in content:
                entry["path"] = content["path"]

            for r in rows:
                r.is_active = r is target
            target.activated_by = actor
            target.activated_at = ts
            if own_edit:
                target.activation_path = "owner_edit"
            target.activation_history = [*(target.activation_history or []), entry]

        return {k: v for k, v in entry.items() if k != "seq"}
