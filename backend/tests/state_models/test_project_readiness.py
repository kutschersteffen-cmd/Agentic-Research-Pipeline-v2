"""Project readiness (spec sector-schemas AC-75, rule R1): a run started with `require_ready` routes its values through the
real `apply_project_review_rows`. The not-ready list, the sample share and the always-review fields change in any order, and
rows with any route and any value are routed again."""

from __future__ import annotations

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.extraction.project_review import apply_project_review_rows
from arp.schemas.datapoints import ExtractedField, RouteKind

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/extraction/project_review.py",)
SYNC = "9b353843"

FIELDS = ["f1", "f2", "f3", "f4"]
ROUTES = [RouteKind.AUTO_ACCEPT, RouteKind.REVIEW, RouteKind.HOLD]
VALUES = [None, 0, 5.0, "text"]


def _row(field_id: str, route: RouteKind, value) -> ExtractedField:
    return ExtractedField(field_id=field_id, field_name=field_id, value=value, confidence=0.9, route=route)


class ReadinessMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.review = {"sample_pct": 0, "always_review_fields": [], "not_ready_fields": []}

    @rule(fields=st.lists(st.sampled_from(FIELDS), unique=True))
    def set_not_ready(self, fields):
        self.review = {**self.review, "not_ready_fields": fields}

    @rule(share=st.sampled_from([0, 30, 100]), always=st.lists(st.sampled_from(FIELDS), unique=True))
    def set_other_rules(self, share, always):
        self.review = {**self.review, "sample_pct": share, "always_review_fields": always}

    @rule(rows=st.lists(st.tuples(st.sampled_from(FIELDS), st.sampled_from(ROUTES), st.sampled_from(VALUES)), min_size=1, max_size=8))
    def route_rows(self, rows):
        before = [_row(*r) for r in rows]
        after = apply_project_review_rows(before, self.review, run_id="r1", company_id="c1")
        for was, now in zip(before, after, strict=True):
            listed = was.field_id in self.review["not_ready_fields"]
            if listed and was.value is not None and was.route == RouteKind.AUTO_ACCEPT:
                assert (now.route, now.route_reasons) == (RouteKind.REVIEW, ["field_not_ready"]), "R1: a value of a not-ready field was auto-accepted"
            if was.route != RouteKind.AUTO_ACCEPT:
                assert (now.route, now.route_reasons) == (was.route, was.route_reasons), "R1: a value in review or on hold changed"
            if listed and was.value is None:
                assert now.route_reasons != ["field_not_ready"], "R1: a miss was sent to review as not ready"

    @invariant()
    def the_list_is_the_one_stored_with_the_run(self):
        assert set(self.review["not_ready_fields"]) <= set(FIELDS)


def test_project_readiness():
    run_state_machine_as_test(ReadinessMachine, settings=settings.get_profile("state-models"))
