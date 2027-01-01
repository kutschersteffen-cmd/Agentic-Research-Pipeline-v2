"""Reference tables (spec rule-core T1): whatever order drafts are saved, discarded and released in, a released version never changes and
the version numbers have no gaps. The real store runs on Postgres."""

from __future__ import annotations

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from sqlalchemy import create_engine, text

from arp.domains.transition import reference_tables as tables

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/domains/transition/reference_tables.py",)
SYNC = "ebc9558a"


def _body(value: int) -> tables.TableBody:
    return tables.TableBody(name="Limit", value_kind="number", rows=[tables.ReferenceRow(value=value, source="policy")])


class TableMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        with create_engine(dsn).begin() as conn:
            conn.execute(text("DELETE FROM app_documents WHERE namespace = 'reference_tables'"))
        self.table_id = self.rev = self.draft = None
        self.released: list[int] = []  # the value of each version

    def _seen(self, view) -> None:
        self.rev = view.rev if view else None
        self.table_id = view.table_id if view else None

    @rule(value=st.integers(0, 3))
    def save(self, value):
        self._seen(tables.save_draft(self.table_id, self.rev, _body(value)) if self.table_id else tables.create_table(_body(value)))
        self.draft = value

    @rule()
    def discard(self):
        if self.table_id:
            self._seen(tables.save_draft(self.table_id, self.rev, None))
            self.draft = None

    @rule()
    def release(self):
        if not self.table_id:
            return
        try:
            self._seen(tables.release(self.table_id, self.rev, "alice"))
        except tables.Conflict:
            assert self.draft is None, "T1: a draft was not released"
        else:
            assert self.draft is not None, "T1: a version was made without a draft"
            self.released.append(self.draft)
            self.draft = None

    @invariant()
    def versions_stay(self):
        if not self.table_id:
            assert not self.released, "T1: a released table is gone"
            return
        seen = tables.get_table(self.table_id)
        assert [v.version for v in seen.versions] == list(range(1, len(self.released) + 1)), "T1: the version numbers have a gap"
        assert [v.body.rows[0].value for v in seen.versions] == self.released, "T1: a released version changed"
        assert (seen.draft and seen.draft.rows[0].value) == self.draft, "T1: the draft is another one"


def test_reference_tables(pg):
    run_state_machine_as_test(lambda: TableMachine(pg), settings=settings.get_profile("state-models"))
