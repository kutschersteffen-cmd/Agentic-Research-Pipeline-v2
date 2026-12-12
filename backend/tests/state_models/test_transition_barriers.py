"""Four-eyes 4-pillar barrier governance state model (spec transition-pipeline-v2 TB1..TB5).

Exercises `apply_propose_transition` and `apply_ratify_transition` across arbitrary sequences of
two analysts and two approvers proposing, ratifying (`accept=True`), and rejecting (`accept=False`).
"""

from __future__ import annotations

import copy

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.domains.transition.engine_store import apply_propose_transition, apply_ratify_transition
from arp.domains.transition.store import Conflict, Forbidden

KNOWN_BROKEN: dict[str, str] = {}
COVERS = ("arp/domains/transition/engine_store.py",)
SYNC = "9f9254d"

ACTORS = [
    ("analyst_a", False),
    ("analyst_b", False),
    ("approver_c", True),
    ("approver_d", True),
]
RATINGS = ["H", "M", "L"]


class TransitionBarrierMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.state: dict | None = None
        self.expected_live: str | None = None
        self.expected_has_ratified: bool = False
        self.expected_audit_len: int = 0

    @rule(
        actor=st.sampled_from(ACTORS),
        rating=st.sampled_from(RATINGS),
    )
    def propose(self, actor: tuple[str, bool], rating: str) -> None:
        user_id, _ = actor
        before_live = self.state.get("rating") if self.state else None
        updated = apply_propose_transition(
            self.state,
            proposed_rating=rating,
            rationale=f"Evidence update to {rating}",
            by=user_id,
        )
        # TB4: proposing on an already-ratified (or bundled) cell must not mutate live rating
        assert updated.get("rating") == before_live or "TB4" in KNOWN_BROKEN, (
            f"TB4: propose mutated live rating from {before_live} to {updated.get('rating')}"
        )
        assert updated.get("proposed_rating") == rating or "TB4" in KNOWN_BROKEN, (
            f"TB4: proposed_rating {updated.get('proposed_rating')} != {rating}"
        )
        self.state = updated
        self.expected_audit_len += 1

    @rule(
        actor=st.sampled_from(ACTORS),
        accept=st.booleans(),
    )
    def ratify(self, actor: tuple[str, bool], accept: bool) -> None:
        user_id, is_approver = actor
        before = copy.deepcopy(self.state)
        has_open = bool(before and before.get("proposed_rating"))
        is_self = bool(before and before.get("proposed_by") == user_id)

        error = None
        updated = None
        try:
            updated = apply_ratify_transition(self.state, accept=accept, by=user_id, is_approver=is_approver)
        except (Forbidden, Conflict) as exc:
            error = exc

        if not is_approver or (has_open and is_self):
            assert isinstance(error, Forbidden) or "TB1" in KNOWN_BROKEN, (
                f"TB1: expected Forbidden for actor={user_id} approver={is_approver} self={is_self}, got {error!r}"
            )
            assert self.state == before or "TB1" in KNOWN_BROKEN, "TB1: forbidden ratify mutated cell state"
            return

        if not has_open:
            assert isinstance(error, Conflict) or "TB2" in KNOWN_BROKEN, (
                f"TB2: expected Conflict when no open proposal exists, got {error!r}"
            )
            assert self.state == before or "TB2" in KNOWN_BROKEN, "TB2: conflict ratify mutated cell state"
            return

        assert error is None and updated is not None
        self.expected_audit_len += 1
        assert len(updated.get("audit") or []) == self.expected_audit_len or "TB3" in KNOWN_BROKEN, (
            f"TB3: audit length {len(updated.get('audit') or [])} != {self.expected_audit_len}"
        )

        if accept:
            expected_rating = before["proposed_rating"]
            assert (
                updated.get("status") == "ratified"
                and updated.get("rating") == expected_rating
                and updated.get("proposed_rating") is None
            ) or "TB3" in KNOWN_BROKEN, f"TB3: accept=True failed to ratify ({updated})"
            self.expected_live = expected_rating
            self.expected_has_ratified = True
        else:
            expected_status = "ratified" if self.expected_has_ratified else "bundled"
            assert (
                updated.get("rating") == self.expected_live
                and updated.get("proposed_rating") is None
                and updated.get("status") == expected_status
            ) or "TB5" in KNOWN_BROKEN, (
                f"TB5: accept=False corrupted cell (live={updated.get('rating')}, "
                f"expected_live={self.expected_live}, status={updated.get('status')}, expected={expected_status})"
            )
        self.state = updated

    @invariant()
    def live_rating_matches_model(self) -> None:
        if self.state is None:
            return
        assert self.state.get("rating") == self.expected_live or "TB4" in KNOWN_BROKEN, (
            f"TB4: live rating {self.state.get('rating')} != expected {self.expected_live}"
        )


def test_transition_barriers() -> None:
    run_state_machine_as_test(TransitionBarrierMachine, settings=settings.get_profile("state-models"))
