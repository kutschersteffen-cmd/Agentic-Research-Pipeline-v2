"""Code links on theme graph nodes (spec ontology-context C1..C3): the real propose_code, review_code and seed_codes
on Postgres. People propose and review in any order; a seed run proposes the codes the product node carries."""

from __future__ import annotations

from contextlib import suppress
from uuid import uuid4

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

import arp.db.models as m
from arp.db.postgres_models import ThemeGraphNodeModel, ThemeNodeCodeModel
from arp.db.session import transaction
from arp.domains.rd_lab.theme_graph import ThemeGraphError, add_node, init_graph
from arp.domains.rd_lab.theme_graph_codes import CodeIn, CodeReviewIn, propose_code, review_code, seed_codes
from arp.domains.rd_lab.theme_graph_models import NodeIn
from arp.schemas.taxonomy import DerivationMethod
from arp.schemas.thematic import ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/domains/rd_lab/theme_graph_codes.py", "arp/domains/rd_lab/theme_graph_review.py")
SYNC = "4ccaf6b"

CODES = ["8501.10", "8501.20"]
PEOPLE = ["A", "B", "C"]


class CodesMachine(RuleBasedStateMachine):
    def __init__(self, tmp_path) -> None:
        super().__init__()
        store = TaxonomyStore(tmp_path / uuid4().hex)
        self.taxonomy = store.create("T", ThemeDefinition(name="T", description="d", activities=[]), DerivationMethod.MANUAL)
        init_graph(self.taxonomy, "tester")
        proposer = {"kind": "user", "id": "tester"}
        self.node = add_node(self.taxonomy, NodeIn(
            kind="ProductTechnology", name="Motor", methodology_version="v1", proposer=proposer,
            sources=[{"title": "t", "quote": "q"}])).node_id
        with transaction() as session:
            session.get(ThemeGraphNodeModel, (self.taxonomy.taxonomy_id, 1, self.node)).industry_codes = [
                {"scheme": "HS", "code": "8501.10"}]
        self.rejected: set[str] = set()

    def rows(self) -> list[ThemeNodeCodeModel]:
        with transaction() as session:
            rows = list(session.scalars(select(ThemeNodeCodeModel).where(
                ThemeNodeCodeModel.taxonomy_id == self.taxonomy.taxonomy_id).order_by(ThemeNodeCodeModel.code_id)))
            session.expunge_all()
            return rows

    @rule(person=st.sampled_from(PEOPLE), code=st.sampled_from(CODES))
    def propose(self, person, code):
        with suppress(ThemeGraphError):  # a refusal, such as an existing live link
            propose_code(self.taxonomy, CodeIn(node_id=self.node, scheme="HS2022", code=code, match="exact"), person)

    @rule(person=st.sampled_from(PEOPLE), pick=st.integers(0, 5), decision=st.sampled_from(["approve", "reject"]),
          reason=st.sampled_from(["", "wrong heading"]))
    def review(self, person, pick, decision, reason):
        rows = self.rows()
        if not rows:
            return
        row = rows[pick % len(rows)]
        try:
            review_code(self.taxonomy, CodeReviewIn(code_id=row.code_id, decision=decision, reason=reason), person)
        except ThemeGraphError:
            return
        except IntegrityError as e:  # the table refused what the code let through
            if "four_eyes" in str(e.orig):
                raise AssertionError(f"C3: {person} reviewed their own or an unreviewed link: {e.orig}") from e
            raise AssertionError(f"C1: a rejected link was changed again: {e.orig}") from e

    @rule()
    def seed(self):
        try:
            seed_codes(self.taxonomy)
        except IntegrityError as e:  # the unique index refused a second live link
            raise AssertionError(f"C2: seed linked a code twice: {e.orig}") from e

    @invariant()
    def c1_a_rejected_link_never_changes_status(self):
        rows = self.rows()
        now_rejected = {r.code_id for r in rows if r.status == "rejected"}
        assert self.rejected <= now_rejected or "C1" in KNOWN_BROKEN, f"C1: {self.rejected - now_rejected} left rejected"
        self.rejected |= now_rejected

    @invariant()
    def c2_one_live_link_per_node_scheme_and_code(self):
        live = [(r.node_id, r.scheme, r.code) for r in self.rows() if r.status != "rejected"]
        assert len(live) == len(set(live)) or "C2" in KNOWN_BROKEN, f"C2: live links {live}"

    @invariant()
    def c3_an_approved_link_has_another_reviewer(self):
        bad = [r.code_id for r in self.rows() if r.status == "approved" and r.reviewed_by in (None, r.proposed_by)]
        assert not bad or "C3" in KNOWN_BROKEN, f"C3: approved by the proposer: {bad}"


def test_theme_node_codes(pg, tmp_path):
    with transaction() as session:
        session.add_all([m.BackboneCode(scheme="HS2022", code=c, label=c, level=4, parent_code=None, source="s") for c in CODES])
    run_state_machine_as_test(lambda: CodesMachine(tmp_path), settings=settings.get_profile("state-models"))


