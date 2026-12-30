"""A project's stored calculations (spec calculation-workbench C1..C8): inputs stored and decided, a printed value stored,
versions released, the step run, queued twice or run by two workers at once, and one company's cases saved and decided by two
people who sign in. Project esg has one company and one calculation, `Renewable share = Renewable energy / Total energy use * 100`,
so Results is checked against the cells it shows itself."""

from __future__ import annotations

import threading
from datetime import timedelta

import pytest
from hypothesis import Phase
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule, run_state_machine_as_test
from sqlalchemy import create_engine, text

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.domains.argus.calculations import step
from tests.postgres_helpers import reset_postgres_tables
from tests.test_argus_projects_api import _company, _copy, client, run_store, settings  # noqa: F401 - fixtures
from tests.test_calculations_api import CALC, ESG, NOW, _f, _fid, _schema, _store

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/domains/argus/calculations/step.py", "arp/domains/argus/calculations/overlay.py", "arp/domains/argus/calculations/store.py",
          "arp/domains/argus/calculations/cases.py")
SYNC = "d796e3d74"

RESULT, PARTS = "Renewable share", ("Renewable energy", "Total energy use")
FORMULAS = ["[Renewable energy] / [Total energy use] * 100", "[Renewable energy] * 100 / [Total energy use]"]  # one value, two texts
PEOPLE = ["u_one", "u_two"]  # two analysts who sign in: nobody approves a case of their own
DECIDES = {"approve": "proposed", "reject": "proposed", "withdraw": "proposed", "end": "approved"}  # decision -> the state a case must be in


class CalculationMachine(RuleBasedStateMachine):
    def __init__(self, http, settings_, runs, dsn) -> None:
        super().__init__()
        reset_postgres_tables(dsn)  # every sequence starts from one company and no calculation
        self.client, self.settings, self.run_store, self.dsn = http, settings_, runs, dsn
        self.engine = create_engine(dsn)
        self.company = _company("Beta")
        self.client.patch(ESG, json={"universe": [self.company]})
        assert _copy(self.client, _schema(settings_)).status_code == 200
        self.runs = 0
        self.printed = False  # a run holds a printed value of the result field
        self.calculation: dict | None = None
        self.released: dict[int, list[str]] = {}  # version -> its ways, as released
        self.cases: dict[str, dict] = {}  # case id -> its state and author, as the rules say they must be
        self.approved_once: set[str] = set()

    def _store(self, fields: list[dict], approve: bool) -> None:
        self.runs += 1
        _store(self.run_store, f"r{self.runs}", {self.company: fields}, approve=approve, started=NOW + timedelta(minutes=self.runs))

    @rule(energy=st.sampled_from([1_000, 2_000]), total=st.sampled_from([5_000, 8_000]), approve=st.booleans())
    def inputs_are_stored(self, energy, total, approve):
        self._store([_f(PARTS[0], energy, route="auto_accept" if approve else "review"),
                     _f(PARTS[1], total, route="auto_accept" if approve else "review")], approve)

    @rule()
    def other_inputs_arrive_after_the_step(self):
        """The result stands from some approved inputs; a newer run approves other ones and the step has not run again: Results must not show it."""
        self._store([_f(PARTS[0], 1_000), _f(PARTS[1], 5_000)], True)
        if not self.released:
            self._release(0)
        step.run(ESG.rsplit("/", 1)[1], self.settings)
        self._store([_f(PARTS[0], 2_000), _f(PARTS[1], 8_000)], True)

    @rule(value=st.sampled_from([20, 30]), approve=st.booleans())
    def a_printed_value_is_stored(self, value, approve):
        self._store([_f(RESULT, value, route="auto_accept" if approve else "review")], approve)
        self.printed = True

    @rule(which=st.sampled_from([0, 1]))
    def a_version_is_released(self, which):
        self._release(which)

    def _release(self, which: int) -> None:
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

    def _sign_in(self, who: str) -> None:
        app.dependency_overrides[current_user] = lambda: Principal(user_id=who, name=who, role="analyst")

    def _case_url(self) -> str:
        return f"{CALC}/{self.calculation['calculation_id']}/cases"

    @rule(total=st.sampled_from([4_000, 6_000]), who=st.sampled_from(PEOPLE))
    def a_case_is_saved(self, total, who):
        self._save(total, who)

    @rule(total=st.sampled_from([4_000, 6_000]))
    def a_case_is_saved_and_approved_by_the_other_person(self, total):  # the second time it takes the place of the approved one
        self._save(total, PEOPLE[0])
        self._decide(len(self.cases) - 1, "approve", PEOPLE[1])

    def _save(self, total: int, who: str) -> None:
        if not self.released:  # a case needs a released calculation: release one first, so that cases are reached early
            self._release(0)
        self._sign_in(who)
        body = {"values": {_fid(PARTS[1]): {"own": total, "source": "Report"}}}
        saved = self._post(self._case_url(), {"company_id": self.company, "year": 2025, "body": body, "reason": "Checked"})
        assert saved.status_code == 201, f"C6: a case could not be saved: {saved.text}"
        for known in self.cases.values():
            known["state"] = "withdrawn" if known["state"] == "proposed" else known["state"]  # the one proposed before gives way
        self.cases[saved.json()["case_id"]] = {"state": "proposed", "author": who}

    def _post(self, url: str, body: dict):
        try:
            return self.client.post(url, json=body)
        except Exception as exc:  # noqa: BLE001 - a database that refuses the write is the finding (the unique indexes of the cases)
            raise AssertionError(f"C6: the write of a case failed: {exc!r}") from exc

    @precondition(lambda self: bool(self.cases))
    @rule(pick=st.integers(0, 50), decision=st.sampled_from(sorted(DECIDES)), who=st.sampled_from(PEOPLE))
    def a_case_is_decided(self, pick, decision, who):
        self._decide(pick, decision, who)

    def _decide(self, pick: int, decision: str, who: str) -> None:
        case_id = list(self.cases)[pick % len(self.cases)]
        known = self.cases[case_id]
        self._sign_in(who)
        reply = self._post(f"{self._case_url()}/{case_id}/decision", {"decision": decision})
        right_state = known["state"] == DECIDES[decision]
        own = who == known["author"]
        allowed = right_state and not (decision in ("approve", "reject") and own) and not (decision == "withdraw" and not own)
        if reply.status_code == 200:
            assert right_state, f"C7: a {known['state']} case was decided with {decision}"
            assert allowed, f"C8: {who} approved or rejected a case of their own, or took back one of another"
        else:
            assert reply.status_code == 409 and not allowed, f"C6: a decision that was allowed was refused (two approved cases of one company and year?): {reply.status_code} {reply.text}"
            return
        if decision == "approve":
            for other in self.cases.values():
                other["state"] = "ended" if other["state"] == "approved" else other["state"]
            self.approved_once.add(case_id)
        known["state"] = {"approve": "approved", "reject": "rejected", "withdraw": "withdrawn", "end": "ended"}[decision]

    def _stored_case_is_the_approved_one(self) -> None:
        row = next((r for r in self.client.get(f"{CALC}/{self.calculation['calculation_id']}/results").json()["rows"] if r["company_id"] == self.company), None) \
            if self.calculation else None
        approved = next((i for i, c in self.cases.items() if c["state"] == "approved"), None)
        assert row is None or row["case_id"] == approved, f"C5: the stored result is made with case {row['case_id']}, the approved one is {approved}"

    @rule()
    def the_step_runs(self):
        step.run(ESG.rsplit("/", 1)[1], self.settings)
        self._stored_case_is_the_approved_one()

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
        self._stored_case_is_the_approved_one()

    @rule()
    def the_step_is_queued_twice(self):
        for _ in range(2):
            step.queue(ESG.rsplit("/", 1)[1], self.settings)

    def teardown(self) -> None:
        self.engine.dispose()

    @invariant()
    def rules_hold(self):
        body = self.client.get(f"{ESG}/results").json()
        row = next((r for r in body["rows"] if r["company_id"] == self.company), None)
        cell = row and row["values"].get(_fid(RESULT))
        if self.printed and cell is not None:
            assert not cell.get("calculation"), "C1: a printed value of the result field was replaced by a calculated one"
        if cell is not None and cell.get("calculation"):
            case_id = cell["calculation"].get("case_id")
            assert case_id is None or case_id in self.approved_once, "C5: a value is made with a case that was never approved"
            energy, total = (row["values"].get(_fid(n)) for n in PARTS)
            if case_id is None:  # a case puts its own number in place of one input
                assert energy and total and energy["status"] == total["status"] == "approved", (
                    f"C2: a calculated value is shown while an input is open or missing ({energy}, {total})")
                assert abs(cell["value"] - energy["value"] / total["value"] * 100) < 1e-6, "C2: the calculated value is not from the inputs shown"
            assert cell["calculation"]["version"] in self.released, "C3: a calculated value of a version that was never released"
        with self.engine.connect() as conn:
            waiting = conn.execute(text("SELECT count(*) FROM jobs WHERE kind = 'project_calculations' AND status = 'queued'")).scalar_one()
            current = conn.execute(text("SELECT count(*) - count(DISTINCT (company_id, year)) FROM calculation_results WHERE replaced_at IS NULL")).scalar_one()
            doubled = conn.execute(text(
                "SELECT count(*) FROM (SELECT 1 FROM calculation_cases WHERE state IN ('proposed', 'approved') "
                "GROUP BY calculation_id, company_id, year, state HAVING count(*) > 1) d")).scalar_one()
        assert waiting <= 1, f"C4: {waiting} calculation jobs wait for one project"
        assert current == 0, "C4: a company and year holds two current results"
        assert doubled == 0, "C6: a company, year and calculation holds two proposed or two approved cases"
        if self.calculation is not None:
            states = {c["case_id"]: c["state"] for c in self.client.get(self._case_url()).json()["cases"]}
            assert states == {i: c["state"] for i, c in self.cases.items()}, f"C7: the states of the cases are {states}, not what the decisions made them"
        if self.calculation is not None:
            shown = self.client.get(f"{CALC}/{self.calculation['calculation_id']}").json()["versions"]
            assert [v["version"] for v in shown] == list(range(1, len(self.released) + 1)), "C3: the version numbers do not rise by 1"
            assert {v["version"]: v["body"]["ways"] for v in shown} == self.released, "C3: a released version changed"


# A fault found is reported as it was found: shrinking it takes as long as the run, with Postgres under every step.
PROFILE = hypothesis_settings(hypothesis_settings.get_profile("state-models"), phases=[phase for phase in Phase if phase not in (Phase.explain, Phase.shrink)])


@pytest.mark.timeout(900)  # 60 sequences take about 200 s; a found fault is then shrunk, which takes as long again
def test_calculations(client, settings, run_store, pg):  # noqa: F811 - the fixtures are imported
    app.dependency_overrides[current_user] = lambda: Principal(user_id=PEOPLE[0], name=PEOPLE[0], role="analyst")
    run_state_machine_as_test(lambda: CalculationMachine(client, settings, run_store, pg), settings=PROFILE)
