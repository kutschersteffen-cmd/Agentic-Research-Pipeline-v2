"""Single-company apply-assessment state model (spec transition-pipeline-v2 TA1, TA2).

Runs real `apply_company_assessment` against Postgres `app_documents` (`ti_company_assessments`)
verifying idempotency (1 row, identical score on unchanged inputs) and `provisional` transitions.
"""

from __future__ import annotations

import uuid
from datetime import date

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from arp.config import get_settings
from arp.db import models as m
from arp.db.engine import get_engine
from arp.domains.transition.engine_store import NS_COMPANY_ASSESSMENTS, apply_company_assessment
from arp.domains.transition.projects import FLAGSHIP, get_project

KNOWN_BROKEN: dict[str, str] = {}
COVERS = ("arp/domains/transition/engine_store.py",)
SYNC = "9f9254d"


def _seed_company_with_facts(dsn: str, run_id: str, issuer_isin: str, ver_by_fid: dict[str, int]) -> uuid.UUID:
    with Session(get_engine(dsn)) as s, s.begin():
        comp = m.Company(name=f"StateModelCo {issuer_isin[-4:]}", isic_code="3510", country="DE")
        s.add(comp)
        s.flush()
        s.add(m.CompanyIdentifier(company_id=comp.id, scheme=m.IdScheme.ISIN, value=issuer_isin))
        s.add(m.Run(run_id=run_id, run_type="extraction", status=m.RunStatus.COMPLETED))
        s.flush()
        for fid in ("tp_a_headline_1", "tp_a_headline_2", "tp_a_ambition_3", "tp_a_ambition_4"):
            obs = m.FieldObservation(
                company_id=comp.id,
                field_id=fid,
                field_version=ver_by_fid[fid],
                source_kind=m.SourceKind.EXTRACTION,
                run_id=run_id,
                value={"value": True},
                value_state="found",
                confidence=0.9,
            )
            s.add(obs)
            s.flush()
            s.add(
                m.CompanyFact(
                    company_id=comp.id,
                    field_id=fid,
                    period_end=date(2025, 12, 31),
                    basis="",
                    value={"value": True},
                    status=m.FactStatus.PENDING_REVIEW,
                    observation_id=obs.id,
                )
            )
        return comp.id


class TransitionApplyMachine(RuleBasedStateMachine):
    def __init__(self, dsn: str, schema) -> None:
        super().__init__()
        self.dsn = dsn
        self.schema = schema
        ver_by_fid = {f.field_id: f.version for f in schema.fields}
        self.run_id = f"run_ta_{uuid.uuid4().hex[:8]}"
        self.isin = f"DE{uuid.uuid4().hex[:10].upper()}"
        self.ref = f"isin_{self.isin}"
        self.company_id = _seed_company_with_facts(dsn, self.run_id, self.isin, ver_by_fid)
        self.facts_accepted = False
        self.last_unchanged_snapshot: tuple | None = None

    @rule()
    def accept_all_facts(self) -> None:
        if self.facts_accepted:
            return
        with Session(get_engine(self.dsn)) as s, s.begin():
            rows = s.scalars(
                select(m.CompanyFact).where(
                    m.CompanyFact.company_id == self.company_id,
                    m.CompanyFact.valid_to.is_(None),
                )
            ).all()
            for r in rows:
                r.status = m.FactStatus.APPROVED
            existing_fids = {r.field_id for r in rows}
            for fdef in self.schema.fields[:40]:
                if fdef.field_id in existing_fids:
                    continue
                obs = m.FieldObservation(
                    company_id=self.company_id,
                    field_id=fdef.field_id,
                    field_version=fdef.version,
                    source_kind=m.SourceKind.EXTRACTION,
                    run_id=self.run_id,
                    value={"value": True},
                    value_state="found",
                    confidence=0.9,
                )
                s.add(obs)
                s.flush()
                s.add(
                    m.CompanyFact(
                        company_id=self.company_id,
                        field_id=fdef.field_id,
                        period_end=date(2025, 12, 31),
                        basis="",
                        value={"value": True},
                        status=m.FactStatus.APPROVED,
                        observation_id=obs.id,
                    )
                )
        self.facts_accepted = True
        self.last_unchanged_snapshot = None

    @rule(include_unreviewed=st.booleans())
    def apply(self, include_unreviewed: bool) -> None:
        if not self.facts_accepted and not include_unreviewed:
            return
        res = apply_company_assessment(
            FLAGSHIP,
            self.ref,
            run_id=self.run_id,
            include_unreviewed=include_unreviewed,
            by="analyst_a",
        )
        ov = res["overall_score"]
        snap = (ov["final_score"], ov["barrier_cap"], ov["conclusion_label"])

        if not self.facts_accepted and include_unreviewed:
            assert ov["provisional"] is True or "TA2" in KNOWN_BROKEN, (
                f"TA2: expected provisional=True when pending facts applied, got {ov['provisional']}"
            )
        if self.facts_accepted and not include_unreviewed:
            assert ov["provisional"] is False or "TA2" in KNOWN_BROKEN, (
                f"TA2: expected provisional=False after accepting facts with >=50% coverage, got {ov['provisional']}"
            )
            if self.last_unchanged_snapshot is not None:
                assert snap == self.last_unchanged_snapshot or "TA1" in KNOWN_BROKEN, (
                    f"TA1: repeated apply on unchanged inputs changed {self.last_unchanged_snapshot} -> {snap}"
                )
            self.last_unchanged_snapshot = snap

    @invariant()
    def ta1_at_most_one_row_in_app_documents(self) -> None:
        prefix = f"{FLAGSHIP}:{self.ref}"
        with Session(get_engine(self.dsn)) as s:
            count = s.scalar(
                select(func.count())
                .select_from(m.AppDocument)
                .where(
                    m.AppDocument.namespace == NS_COMPANY_ASSESSMENTS,
                    m.AppDocument.doc_key.like(f"{prefix}%"),
                )
            )
        assert (count or 0) <= 1 or "TA1" in KNOWN_BROKEN, f"TA1: expected <= 1 row in app_documents, got {count}"


def test_transition_apply(pg, monkeypatch) -> None:
    from arp.db.fields import SchemaRegistry
    from arp.domains.argus.public import PRESETS

    monkeypatch.setenv("ARP_POSTGRES_DSN", pg)
    get_settings.cache_clear()
    schema = PRESETS["transition_plan_indicators"]()
    SchemaRegistry(pg).save(schema)
    get_project(FLAGSHIP)
    try:
        run_state_machine_as_test(
            lambda: TransitionApplyMachine(pg, schema),
            settings=settings(settings.get_profile("state-models"), max_examples=15, stateful_step_count=12),
        )
    finally:
        get_settings.cache_clear()
