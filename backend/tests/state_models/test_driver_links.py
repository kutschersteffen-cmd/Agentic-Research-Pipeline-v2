"""Driver links (spec theme-drivers D1..D3): the real propose_driver_link and review_driver_link on Postgres. People
propose and review in any order, in both directions."""

from __future__ import annotations

from uuid import uuid4

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

import arp.db.models as m
from arp.db.postgres_models import DriverLinkModel
from arp.db.session import transaction
from arp.domains.rd_lab.drivers import (
    DriverIn,
    DriverLinkIn,
    DriverLinkReviewIn,
    create_driver,
    propose_driver_link,
    review_driver_link,
)
from arp.domains.rd_lab.theme_graph import ThemeGraphError
from arp.storage.taxonomy_store import TaxonomyStore

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/domains/rd_lab/drivers.py", "arp/domains/rd_lab/theme_graph_review.py")
SYNC = "2320a0e64"

SOURCE = {"url": "https://eur-lex.europa.eu/x", "quote": "q", "location": "Art. 1"}
CODES = ["7208.10", "7208.20"]
DIRECTIONS = ["positive", "negative"]
PEOPLE = ["A", "B", "C"]


class LinksMachine(RuleBasedStateMachine):
    def __init__(self, tmp_path) -> None:
        super().__init__()
        self.store = TaxonomyStore(tmp_path / uuid4().hex)  # code links read no taxonomy
        key = uuid4().hex[:12]  # tables keep the rows of earlier examples, so each example has its own driver
        self.driver_id = create_driver(DriverIn(key=key, kind="regulation", title="D", jurisdiction="EU", stage="adopted",
                                                source=SOURCE), "tester").driver_id
        self.rejected: set[str] = set()

    def rows(self) -> list[DriverLinkModel]:
        with transaction() as session:
            rows = list(session.scalars(select(DriverLinkModel).where(DriverLinkModel.driver_id == self.driver_id).order_by(DriverLinkModel.link_id)))
            session.expunge_all()
            return rows

    @rule(person=st.sampled_from(PEOPLE), code=st.sampled_from(CODES), direction=st.sampled_from(DIRECTIONS))
    def propose(self, person, code, direction):
        body = DriverLinkIn(target="code", scheme="HS2022", code=code, direction=direction, mechanism="cost", band="medium",
                            rationale="r", evidence=dict(SOURCE))
        try:
            propose_driver_link(self.store, self.driver_id, body, person)
        except ThemeGraphError:  # a refusal, such as an existing live link
            pass
        except IntegrityError as e:
            raise AssertionError(f"D2: a second live link was stored: {e.orig}") from e

    @rule(person=st.sampled_from(PEOPLE), pick=st.integers(0, 5), decision=st.sampled_from(["approve", "reject"]),
          reason=st.sampled_from(["", "wrong"]))
    def review(self, person, pick, decision, reason):
        rows = self.rows()
        if not rows:
            return
        row = rows[pick % len(rows)]
        try:
            review_driver_link(DriverLinkReviewIn(link_id=row.link_id, decision=decision, reason=reason), person)
        except ThemeGraphError:
            return
        except IntegrityError as e:  # the table refused what the code let through
            if "four_eyes" in str(e.orig):
                raise AssertionError(f"D3: {person} approved their own or an unreviewed link: {e.orig}") from e
            raise AssertionError(f"D1: a rejected link was changed again: {e.orig}") from e

    @invariant()
    def d1_a_rejected_link_never_changes_status(self):
        now_rejected = {r.link_id for r in self.rows() if r.status == "rejected"}
        assert self.rejected <= now_rejected or "D1" in KNOWN_BROKEN, f"D1: {self.rejected - now_rejected} left rejected"
        self.rejected |= now_rejected

    @invariant()
    def d2_one_live_link_per_driver_target_and_direction(self):
        live = [(r.scheme, r.code, r.direction) for r in self.rows() if r.status != "rejected"]
        assert len(live) == len(set(live)) or "D2" in KNOWN_BROKEN, f"D2: live links {live}"

    @invariant()
    def d3_an_approved_link_has_another_reviewer(self):
        bad = [r.link_id for r in self.rows() if r.status == "approved" and r.reviewed_by in (None, r.proposed_by)]
        assert not bad or "D3" in KNOWN_BROKEN, f"D3: approved by the proposer: {bad}"


def test_driver_links(pg, tmp_path):
    with transaction() as session:
        session.add_all([m.BackboneCode(scheme="HS2022", code=c, label=c, level=4, parent_code=None, source="s") for c in CODES])
    run_state_machine_as_test(lambda: LinksMachine(tmp_path), settings=settings.get_profile("state-models"))
