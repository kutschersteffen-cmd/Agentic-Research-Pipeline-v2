"""Model hybrid recovery with nested calls to force overlap in a deterministic order."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, precondition, rule, run_state_machine_as_test

from arp.retrieval import select_evidence
from arp.retrieval.select_evidence import _try_hybrid

COVERS = ("arp/retrieval/select_evidence.py",)
SYNC = "dde9f01"

FUSED = (["semantic"], "embed")


def fail():
    raise TimeoutError


class HybridRecovery(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.now = 0
        self.retry_at = None
        self.clock = patch.object(select_evidence, "time", SimpleNamespace(monotonic=lambda: self.now))
        self.states = patch.object(select_evidence, "_fusion_states", {})
        self.clock.start()
        self.states.start()

    def teardown(self):
        self.states.stop()
        self.clock.stop()

    @rule(delay=st.sampled_from([0, 1, 29, 30, 31]), fails=st.booleans(), overlap=st.integers(1, 7))
    def search(self, delay, fails, overlap):
        self.now += delay
        if self.retry_at is not None and self.now < self.retry_at:
            fusion = Mock(return_value=FUSED)
            _try_hybrid("A", fusion)
            assert not fusion.called, "H1: attempted fusion during cooldown"
            return

        other = Mock(return_value=FUSED)

        def fuse():
            if self.retry_at is not None:
                for _ in range(overlap):
                    _try_hybrid("A", other)
            return fail() if fails else FUSED

        status = _try_hybrid("A", fuse)[2]
        assert not other.called, "H2: concurrent recovery attempts"
        assert status == ("error" if fails else "healthy" if self.retry_at is None else "recovered"), "H2: probe lost"
        self.retry_at = self.now + 30 if fails else None

    @precondition(lambda self: self.retry_at is None)
    @rule()
    def stale_success(self):
        def slow_success():
            _try_hybrid("A", fail)
            return FUSED

        _try_hybrid("A", slow_success)
        self.retry_at = self.now + 30
        assert _try_hybrid("A", lambda: FUSED)[2] == "cooldown", "H3: stale success cleared cooldown"

    @precondition(lambda self: self.retry_at is None)
    @rule()
    def stale_failure(self):
        def slow_failure():
            _try_hybrid("A", fail)
            self.now += 30
            _try_hybrid("A", lambda: FUSED)
            raise TimeoutError

        _try_hybrid("A", slow_failure)
        assert _try_hybrid("A", lambda: FUSED)[2] == "healthy", "H4: stale failure undid recovery"


def test_hybrid_recovery():
    run_state_machine_as_test(HybridRecovery, settings=settings.get_profile("state-models"))
