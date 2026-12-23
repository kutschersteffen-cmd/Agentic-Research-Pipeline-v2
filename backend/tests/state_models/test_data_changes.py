"""Merges of companies, their undo and edits in between (spec data-hub AC-11, J1 to J3), in any order. The real journal
runs on Postgres; the model remembers which merges are done and what the tables held before each."""

from __future__ import annotations

from datetime import date

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from sqlalchemy import text

from arp.core.auth import Principal
from arp.db.change_journal import AlreadyUndone, InTheWay, undo
from arp.db.company_merge import merged_into
from arp.db.models import CompanyRelation
from arp.db.session import transaction
from arp.domains.data_hub.changes import merge_companies
from tests.test_company_merge_fixes import _company, db  # noqa: F401

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/db/change_journal.py", "arp/domains/data_hub/changes.py")
SYNC = "dc08dd115"

ANA = Principal(user_id="ana", name="Ana", role="analyst")
WATCHED = ("companies", "company_identifiers", "company_relations", "securities")
THREE = st.sampled_from([0, 1, 2])


class ChangesMachine(RuleBasedStateMachine):
    def __init__(self, dsn: str) -> None:
        super().__init__()
        self.dsn = dsn
        with transaction(dsn) as s:
            s.execute(text("DELETE FROM company_relations"))
            s.execute(text("DELETE FROM securities"))
            s.execute(text("DELETE FROM company_identifiers"))  # the companies of earlier sequences stay, without a name to find
            self.companies = [_company(s, f"Company {i}", f"DE000A00000{i}") for i in range(3)]
            for i, company in enumerate(self.companies):
                s.execute(text("INSERT INTO securities (security_id, name, asset_class, currency, company_uuid) "
                               "VALUES (:i, 'x', 'equity', 'EUR', :c)"), {"i": f"S{i}", "c": company})
            s.add_all(CompanyRelation(  # a merge deletes the relation between its two companies
                subject_id=self.companies[a], object_id=self.companies[b], kind="supplier_of", source="t",
                effective_date=date(2024, 1, 1), published_at=date(2024, 6, 1)) for a, b in ((0, 1), (1, 2), (2, 0)))
        self.changes: list[dict] = []  # each: id, drop, before, held, others, undone
        self.others = 0  # edits outside a change, and changes undone out of order: `before` no longer holds after them

    def rows(self) -> dict[str, list[str]]:
        with transaction(self.dsn) as s:
            return {t: sorted(s.scalars(text(f'SELECT x::text FROM "{t}" x'))) for t in WATCHED}

    def securities_of(self, company: int) -> set[str]:
        with transaction(self.dsn) as s:
            return set(s.scalars(text("SELECT security_id FROM securities WHERE company_uuid = :c"), {"c": self.companies[company]}))

    @rule(keep=THREE, drop=THREE)
    def merge(self, keep, drop):
        before, held = self.rows(), self.securities_of(drop)
        try:
            with transaction(self.dsn) as s:
                change = merge_companies(s, self.companies[keep], self.companies[drop], ANA).change_id
        except ValueError:
            assert self.rows() == before, "J3: a refused merge wrote something"
            return
        self.changes.append({"id": change, "drop": drop, "before": before, "held": held, "others": self.others, "undone": False})

    @rule(which=st.integers(0, 5))
    def undo(self, which):
        if not self.changes:
            return
        change = self.changes[which % len(self.changes)]
        now = self.rows()
        try:
            with transaction(self.dsn) as s:
                undo(s, change["id"], ANA)
        except (AlreadyUndone, InTheWay) as refused:
            assert isinstance(refused, AlreadyUndone) == change["undone"], "J2: an undone change was not refused as such"
            assert self.rows() == now, "J3: a refused undo wrote something"
            return
        assert not change["undone"], "J2: a change was undone twice"
        change["undone"] = True
        assert change["held"] <= self.securities_of(change["drop"]), "J3: undo left a security behind"
        later = self.changes[self.changes.index(change) + 1:]
        if not all(c["undone"] for c in later):
            self.others += 1
        elif change["others"] == self.others:
            assert self.rows() == change["before"], "J3: undo did not restore every row"

    @rule(security=THREE, owner=THREE)
    def edit(self, security, owner):
        """Somebody assigns a security by hand, to a company that is still there."""
        if self.gone(owner):
            return
        with transaction(self.dsn) as s:
            s.execute(text("UPDATE securities SET company_uuid = :c WHERE security_id = :i"), {"c": self.companies[owner], "i": f"S{security}"})
        self.others += 1

    def gone(self, company: int) -> bool:
        return any(c["drop"] == company and not c["undone"] for c in self.changes)

    @invariant()
    def j1_merged_away_or_current(self):
        with transaction(self.dsn) as s:
            for i, company in enumerate(self.companies):
                away = merged_into(s, company) is not None
                assert away == self.gone(i), f"J1: company {i} merged away: {away}"
                assert not (away and self.securities_of(i)), f"J1: company {i} is merged away and still has securities"


def test_data_changes(db):  # noqa: F811
    run_state_machine_as_test(lambda: ChangesMachine(db), settings=settings.get_profile("state-models"))
