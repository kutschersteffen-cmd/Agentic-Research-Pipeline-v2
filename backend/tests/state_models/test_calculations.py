"""A project's stored calculations (spec calculation-workbench C1..C4): inputs stored and decided, a printed value stored,
versions released, the step run, queued twice or run by two workers at once. Project esg has one company and one calculation,
`Renewable share = Renewable energy / Total energy use * 100`, so Results is checked against the cells it shows itself."""

from __future__ import annotations

import threading
from datetime import timedelta

from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from sqlalchemy import create_engine, text

from arp.domains.argus.calculations import step
from tests.postgres_helpers import reset_postgres_tables
from tests.test_argus_projects_api import _company, _copy, client, run_store, settings  # noqa: F401 - fixtures
from tests.test_calculations_api import CALC, ESG, NOW, _f, _fid, _schema, _store

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/domains/argus/calculations/step.py", "arp/domains/argus/calculations/overlay.py", "arp/domains/argus/calculations/store.py")
SYNC = "b50a7ed09"

RESULT, PARTS = "Renewable share", ("Renewable energy", "Total energy use")
FORMULAS = ["[Renewable energy] / [Total energy use] * 100", "[Renewable energy] * 100 / [Total energy use]"]  # one value, two texts


class CalculationMachine(RuleBasedStateMachine):
    def __init__(self, http, settings_, runs, dsn) -> None:
        super().__init__()
        reset_postgres_tables(dsn)  # every sequence starts from one company and no calculation
        self.client, self.settings, self.run_store, self.engine = http, settings_, runs, create_engine(dsn)
        self.company = _company("Beta")
        self.client.patch(ESG, json={"universe": [self.company]})
        assert _copy(self.client, _schema(settings_)).status_code == 200
        self.runs = 0
        self.printed = False  # a run holds a printed value of the result field
        self.calculation: dict | None = None
        self.released: dict[int, list[str]] = {}  # version -> its ways, as released

    def teardown(self) -> None:
        self.engine.dispose()

    def _store(self, fields: list[dict], approve: bool) -> None:
        self.runs += 1
        _store(self.run_store, f"r{self.runs}", {self.company: fields}, approve=approve, started=NOW + timedelta(minutes=self.runs))

    @rule(energy=st.sampled_from([1_000, 2_000]), total=st.sampled_from([5_000, 8_000]), approve=st.booleans())
    def inputs_are_stored(self, energy, total, approve):
        self._store([_f(PARTS[0], energy, route="auto_accept" if approve else "review"),
                     _f(PARTS[1], total, route="auto_accept" if approve else "review")], approve)

    @rule(value=st.sampled_from([20, 30]), approve=st.booleans())
    def a_printed_value_is_stored(self, value, approve):
        self._store([_f(RESULT, value, route="auto_accept" if approve else "review")], approve)
        self.printed = True

    @rule(which=st.sampled_from([0, 1]))
    def a_version_is_released(self, which):
        if self.calculation is None:
            made = self.client.post(CALC, json={"field_id": _fid(RESULT)})
            assert made.status_code == 201, made.text
            self.calculation = made.json()
        url = f"{CALC}/{self.calculation['calculation_id']}"
        rev = self.client.get(url).json()["rev"]
        saved = self.client.put(f"{url}/draft", json={"rev": rev, "body": {"ways": [FORMULAS[which]]}})
        assert saved.status_code == 200, saved.text
        done = self.client.post(f"{url}/release", json={"rev": saved.json()["rev"]})
        assert done.status_code == 200, done.text
        self.released[len(self.released) + 1] = [FORMULAS[which]]

    @rule()
    def the_step_runs(self):
        step.run(ESG.rsplit("/", 1)[1], self.settings)

    @rule()
    def two_workers_run_the_step_at_once(self):
        errors: list[BaseException] = []

        def work() -> None:
            try:
                step.run(ESG.rsplit("/", 1)[1], self.settings)
            except BaseException as exc:  # noqa: BLE001 - what a worker would die of is the finding
                errors.append(exc)

        threads = [threading.Thread(target=work) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert not errors, f"C4: two workers wrote at once: {errors[0]!r}"

    @rule()
    def the_step_is_queued_twice(self):
        for _ in range(2):
            step.queue(ESG.rsplit("/", 1)[1], self.settings)

    @invariant()
    def rules_hold(self):
        body = self.client.get(f"{ESG}/results").json()
        row = next((r for r in body["rows"] if r["company_id"] == self.company), None)
        cell = row and row["values"].get(_fid(RESULT))
        if self.printed and cell is not None:
            assert not cell.get("calculation"), "C1: a printed value of the result field was replaced by a calculated one"
        if cell is not None and cell.get("calculation"):
            energy, total = (row["values"].get(_fid(n)) for n in PARTS)
            assert energy and total and energy["status"] == total["status"] == "approved", (
                f"C2: a calculated value is shown while an input is open or missing ({energy}, {total})")
            assert abs(cell["value"] - energy["value"] / total["value"] * 100) < 1e-6, "C2: the calculated value is not from the inputs shown"
            assert cell["calculation"]["version"] in self.released, "C3: a calculated value of a version that was never released"
        with self.engine.connect() as conn:
            waiting = conn.execute(text("SELECT count(*) FROM jobs WHERE kind = 'project_calculations' AND status = 'queued'")).scalar_one()
            current = conn.execute(text("SELECT count(*) - count(DISTINCT (company_id, year)) FROM calculation_results WHERE replaced_at IS NULL")).scalar_one()
        assert waiting <= 1, f"C4: {waiting} calculation jobs wait for one project"
        assert current == 0, "C4: a company and year holds two current results"
        if self.calculation is not None:
            shown = self.client.get(f"{CALC}/{self.calculation['calculation_id']}").json()["versions"]
            assert [v["version"] for v in shown] == list(range(1, len(self.released) + 1)), "C3: the version numbers do not rise by 1"
            assert {v["version"]: v["body"]["ways"] for v in shown} == self.released, "C3: a released version changed"


def test_calculations(client, settings, run_store, pg):  # noqa: F811 - the fixtures are imported
    run_state_machine_as_test(lambda: CalculationMachine(client, settings, run_store, pg), settings=hypothesis_settings.get_profile("state-models"))
