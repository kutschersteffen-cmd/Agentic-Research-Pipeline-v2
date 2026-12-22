"""Computed fields (spec sector-schemas C1): a computed row is made from two inputs, A and B. Each input is approved,
rejected or edited in any order, and the run's facts are read for publication again after every step. No fact of the
computed row is published while an input's final value differs from the value the row was made from."""

from __future__ import annotations

import tempfile
from pathlib import Path

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.db.runs import RunStore
from arp.job_runtime.review_queue import append_decision
from arp.publish.candidates import run_candidates
from arp.schemas.common import RunManifest
from arp.schemas.review import ReviewDecision
from tests.postgres_helpers import reset_postgres_tables

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/publish/candidates.py", "arp/core/computed_inputs.py")
SYNC = "aa4d4fc4"

RUN, ISSUER = "r1", "ISS"
USED_VALUE = 10


def _key(field_id: str) -> str:
    return f"{ISSUER}:{field_id}:2025-12-31"


def _field(field_id: str, value: float, **extra) -> dict:
    return {"field_id": field_id, "field_name": field_id, "value": value, "unit": None, "canonical_value": float(value),
            "canonical_unit": None, "period_end": "2025-12-31", "route": "auto_accept", "confidence": 1.0, **extra,
            "citations": [{"doc_id": "d1", "doc_type": "10-K", "quote": str(value), "grounded": True, "content_key": "h"}]}


class ComputedMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        reset_postgres_tables(dsn)  # every sequence starts from one run
        self.store = RunStore(dsn, Path(tempfile.mkdtemp()))
        self.store.save_manifest(RunManifest(run_id=RUN, run_type="extraction", created_at="2026-01-01T00:00:00+00:00"))
        used = [{"field_id": f, "period_end": "2025-12-31", "value": USED_VALUE} for f in ("A", "B")]
        self.store.append_result(RUN, {"company_id": "c1", "issuer_key": ISSUER, "issuer_scheme": "LEI", "fields": [
            _field("A", USED_VALUE), _field("B", USED_VALUE), _field("C", 20, computed_used=used)]})
        self.final: dict[str, str | None] = {"A": None, "B": None}  # what each input's last decision did to its value
        self.step_no = 0

    def _decide(self, field_id: str, decision: str, value: float | None = None, step: str = "first", second: bool = False) -> None:
        self.step_no += 1
        append_decision(self.store, RUN, ReviewDecision(
            item_key=_key(field_id), decision=decision, reason_code="confirmed" if decision == "approve" else "wrong_value",
            reviewer=f"u{self.step_no}", user_id=f"u{self.step_no}", role="approver", snapshot_id="s", step=step,
            second_required=second, corrected_value=None if value is None else {"value": value},
            correction_citation=None if value is None else {"doc_id": "d1", "doc_type": "10-K", "quote": "1", "grounded": True, "content_key": "h"}))

    @rule(which=st.sampled_from("AB"))
    def approve(self, which):
        self._decide(which, "approve")
        self.final[which] = "approve"

    @rule(which=st.sampled_from("AB"))
    def reject(self, which):
        self._decide(which, "reject")
        self.final[which] = "reject"

    @rule(which=st.sampled_from("AB"), value=st.sampled_from([USED_VALUE, 11]))
    def edit(self, which, value):  # two people agree on the corrected value
        self._decide(which, "correct", value, second=True)
        self._decide(which, "correct", value, step="second")
        self.final[which] = "same" if value == USED_VALUE else "edit"

    @invariant()
    def rules_hold(self):
        cands, _ = run_candidates(self.store, RUN)
        published = {c.item_key for c in cands}
        changed = any(v in ("reject", "edit") for v in self.final.values())
        assert not (changed and _key("C") in published) or "C1" in KNOWN_BROKEN, (
            f"C1: the computed row was published while an input's final value differs from the one it used ({self.final})")
        assert changed or _key("C") in published, f"C1x: the computed row of unchanged inputs was not published ({self.final})"


def test_computed_fields(pg):
    run_state_machine_as_test(lambda: ComputedMachine(pg), settings=settings.get_profile("state-models"))
