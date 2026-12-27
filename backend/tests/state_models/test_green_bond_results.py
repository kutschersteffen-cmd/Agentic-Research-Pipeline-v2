"""Saved Green Bonds results (spec green-bond-impact G1 to G6) on Postgres: a figure is corrected and confirmed, the assignment of
the report changes and is confirmed, results are saved and released by two people, in any order. Invented data."""

from __future__ import annotations

import uuid
from pathlib import Path

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule, run_state_machine_as_test
from sqlalchemy import create_engine, select, text

from arp.db.green_bond_models import ImpactFigure, ImpactPoolBond
from arp.db.session import transaction
from arp.domains.argus.green_bonds import service
from arp.domains.argus.green_bonds.package import DocumentEntry
from arp.domains.argus.projects.store import ProjectError
from tests.test_green_bonds_api import DAY, _package

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

COVERS = ("arp/domains/argus/green_bonds/sign_off.py", "arp/domains/argus/green_bonds/service.py", "arp/domains/argus/green_bonds/intake.py")
SYNC = "599c6b6e0"

TABLES = "impact_figures, impact_pool_bonds, impact_pools, impact_documents, impact_calculations, bond_lists, bond_terms, holdings, securities, portfolios, app_documents"
PEOPLE = st.sampled_from(["ana", "ben"])


class ResultMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        with create_engine(dsn).begin() as conn:
            conn.execute(text(f"TRUNCATE {TABLES} CASCADE"))
        self.value, self.relation = 1000.0, "covers"
        self.saved: dict[uuid.UUID, tuple[str, str, tuple]] = {}  # result -> who saved it, its report, what it was saved from
        self.released: set[uuid.UUID] = set()
        self.versions: dict[tuple[str, int], float | None] = {}
        self.write()

    def write(self) -> None:
        package = _package(value=self.value)
        package.pools[0].bonds[0].relation = self.relation
        service.import_package(package, "ana")

    @rule(value=st.sampled_from([1000.0, 2000.0]))
    def correct_the_figure(self, value):
        self.value = value
        self.write()

    @rule(relation=st.sampled_from(["covers", "older_bond"]))
    def assign_the_report(self, relation):
        changed, self.relation = relation != self.relation, relation
        self.write()
        if changed:
            assert self.link().confirmed_by is None, "G4: a report assigned in another way is still confirmed"

    @rule(by=PEOPLE)
    def confirm_everything(self, by):
        service.import_package(_package(value=self.value).model_copy(update={
            "bonds": [], "pools": [], "figures": [], "lists": [], "documents": [DocumentEntry(document="alpha.pdf", kind="report", dated="2026-04")]}), by)
        service.confirm_assignment(self.link().security_id, "alpha-1", by)
        for figure in service.figures_to_check("P", DAY, Path("/nowhere")).figures:
            service.check_figure(figure.figure_id, service.FigureCheck(), by)

    @rule(by=PEOPLE)
    def save(self, by):
        saved = service.save_calculation("P", DAY, by).calculation_id
        self.saved[saved] = (by, service.calculation_report(saved), (self.value, self.relation))

    @rule(by=PEOPLE, meanwhile=st.sampled_from([1000.0, 2000.0]))
    def confirm_save_and_release(self, by, meanwhile):
        """The whole way in one step, sometimes with a correction before the release."""
        self.confirm_everything("ana")
        self.save("ana")
        self.correct_the_figure(meanwhile)
        for _ in range(2):  # the second time it is already released
            self.try_to_release(list(self.saved)[-1], by)

    @precondition(lambda self: self.saved)
    @rule(by=PEOPLE, data=st.data())
    def release(self, by, data):
        self.try_to_release(data.draw(st.sampled_from(list(self.saved))), by)

    def try_to_release(self, result, by):
        try:
            service.release(result, by, approves_own=False)
        except ProjectError:
            return
        saver, _, saved_from = self.saved[result]
        assert result not in self.released, "G1: a released result was released again"
        assert by != saver, "G2: somebody released a result they saved themselves"
        assert saved_from == (self.value, self.relation), "G6: a result was released after its figures or reports had changed"
        self.released.add(result)
        self.saved[result] = (saver, service.calculation_report(result), saved_from)

    @precondition(lambda self: self.saved)
    @rule(data=st.data())
    def open_the_report_again(self, data):
        result = data.draw(st.sampled_from(list(self.saved)))
        assert service.calculation_report(result) == self.saved[result][1], "G5: the report of a saved result changed"

    @staticmethod
    def link() -> ImpactPoolBond:
        with transaction() as session:
            link = session.scalars(select(ImpactPoolBond)).one()
            session.expunge(link)
            return link

    @invariant()
    def rules_hold(self):
        with transaction() as session:
            now = {(f.ref, f.version): f.value for f in session.scalars(select(ImpactFigure))}
        assert self.versions.items() <= now.items(), "G3: a stored version of a figure changed"
        self.versions = now


def test_green_bond_results(pg):
    run_state_machine_as_test(lambda: ResultMachine(pg), settings=settings.get_profile("state-models"))
