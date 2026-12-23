"""States of the Data Hub (spec data-hub AC-48, DS1 to DS7): files loaded, replaced and undone, points accepted, a security
matched, and a state sent, released, failed and taken back by two people and one who may decide alone. The real API runs on
Postgres; the model remembers what the data in use has to be."""

from __future__ import annotations

from contextlib import suppress
from datetime import date
from unittest.mock import patch
from uuid import UUID

from hypothesis import Phase, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule, run_state_machine_as_test
from sqlalchemy import text

from arp.core.auth import Principal
from arp.db.change_journal import InTheWay, recording, undo
from arp.db.session import transaction
from arp.domains.data_hub.states import steps
from arp.domains.data_hub.states.matching import match
from arp.domains.data_hub.states.store import SENT, loads_of, read_states
from tests.data_hub_helpers import ALONE, APPROVER, SAP, SIEMENS, Hub, data_hub, esg_file, holdings_file, isin

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/domains/data_hub/states/steps.py", "arp/domains/data_hub/states/store.py", "arp/domains/data_hub/states/loads.py")
SYNC = "dc08dd115"

CARL = Principal(user_id="u_carl", name="Carl", role="approver", roles=["holdings_reader"])
PEOPLE = st.sampled_from([APPROVER, CARL, ALONE])
PRIVATE = isin(5)  # no company until somebody matches it
TABLES = ("change_journal", "data_changes", "app_documents", "app_log_rows", "jobs", "holdings", "security_resolutions", "securities", "portfolio_observations",
          "portfolios", "company_facts", "field_observations", "company_identifiers", "companies", "legacy_companies")
TOMORROW = "2999-01-01"
FILES = {
    "all": holdings_file(P1=[(SIEMENS, "Siemens", 70), (SAP, "SAP", 30)], P2=[(SAP, "SAP", 100)]),
    "unmatched": holdings_file(P1=[(SIEMENS, "Siemens", 60), (PRIVATE, "Private", 40)], P2=[(SAP, "SAP", 100)]),
    "one": holdings_file(P1=[(SIEMENS, "Siemens", 50), (SAP, "SAP", 50)]),
}
# step -> the statuses it starts from and where it leads
STEPS = {
    "send": ({"collecting"}, {"waiting"}),
    "take-back": ({"waiting", "scheduled", "failed"}, {"collecting"}),
    "send-back": ({"waiting", "failed"}, {"collecting"}),
    "release": ({"waiting"}, {"applying", "scheduled"}),
    "retry": ({"failed"}, {"applying"}),
    "go-back": ({"in_use"}, {"in_use"}),
    "go-back/approve": ({"in_use"}, {"collecting"}),
    "go-back/refuse": ({"in_use"}, {"in_use"}),
    "go-back/withdraw": ({"in_use"}, {"in_use"}),
}


def there(*statuses: str):
    """The rule is only drawn while a state has one of these statuses."""
    return precondition(lambda self: self.state_in(*statuses))


class StatesMachine(RuleBasedStateMachine):
    def __init__(self, dsn: str) -> None:
        super().__init__()
        with transaction(dsn) as s:  # what earlier sequences left; a TRUNCATE of every table would take most of the time
            for table in TABLES:
                s.execute(text(f"DELETE FROM {table}"))
        self._open = data_hub(dsn)
        self.hub: Hub = self._open.__enter__()
        self.expected = self.data()
        self.before: list[dict] = []  # the data before each release that is still in use
        self.sent: dict[str, tuple] = {}  # state id -> who sent it, its loads then
        self.asked_by = ""
        self.matched: list = []
        self.now: dict[str, str] = {}  # state id -> status, as the last step left it

    def teardown(self) -> None:
        self._open.__exit__(None, None, None)

    # --- what is there ---

    def data(self) -> dict[str, list]:
        """What a release may change, without the company of the one security that people match in between: that counts at once."""
        found = self.hub.in_use()
        found["resolutions"] = [row for row in found["resolutions"] if row[0] != PRIVATE]  # a match writes the row
        for table, key in (("holdings", 3), ("securities", 0)):
            found[table] = [(PRIVATE,) if row[key] == PRIVATE else row for row in found[table]]
        return found

    def statuses(self) -> dict[str, str]:
        with transaction(self.hub.dsn) as s:
            return {state.state_id: state.status for state in read_states(s)}

    def loads(self, state_id: str) -> list[str]:
        with transaction(self.hub.dsn) as s:
            return sorted(load.model_dump_json() for load in loads_of(s, state_id))

    def state_in(self, *statuses: str) -> str | None:
        return next((state_id for state_id, status in self.now.items() if status in statuses), None)

    # --- the new state ---

    @rule(who=PEOPLE, name=st.sampled_from(["unmatched", "unmatched", "all", "one"]), as_of=st.sampled_from(["2026-11-30", "2026-12-15"]), replace=st.booleans())
    def load(self, who, name, as_of, replace):
        self.load_file(who, FILES[name], "holdings", as_of, replace)

    @rule(who=PEOPLE, value=st.sampled_from([100, 900]), replace=st.booleans())
    def load_values(self, who, value, replace):
        self.load_file(who, esg_file(c_siemens=value, c_sap=5), "esg", "2026-11-30", replace)

    def load_file(self, who: Principal, data: bytes, feed: str, as_of: str, replace: bool) -> None:
        answer = self.hub.act_as(who).upload("/loads", data, feed, as_of, replace=str(replace).lower())
        assert answer.status_code == 201 or (answer.status_code == 409 and not replace), answer.text

    @rule(which=st.integers(0, 5))
    def undo_load(self, which):
        if loads := [load["load_id"] for load in self.hub.get("/loads")["loads"] if load["state_id"]]:  # without a state: loaded before the Data Hub
            assert self.hub.post(f"/loads/{loads[which % len(loads)]}/undo").status_code in (200, 409)

    @rule()
    def accept_points(self):
        points = [p["point_id"] for p in self.hub.state()["points"] if p["kind"] in ("missing_holdings", "no_esg")]
        if points:
            assert self.hub.post("/points/accept", point_ids=points, reason="Closed", valid="state").status_code == 200

    @there("collecting")
    @rule()
    def match_private(self):
        with transaction(self.hub.dsn) as s, recording(s, "match", "Matched Private", CARL, {"security_id": PRIVATE, "company_ids": [self.hub.sap]}) as change:
            match(s, PRIVATE, UUID(self.hub.sap), "Carl")
            self.matched.append(change.change_id)

    @precondition(lambda self: self.matched)
    @rule()
    def undo_match(self):
        with suppress(InTheWay), transaction(self.hub.dsn) as s:  # in the way: a release wrote the security again
            undo(s, self.matched[-1], CARL)
            self.matched.pop()

    # --- the steps ---

    def take(self, step: str, state_id: str, who: Principal, **body) -> bool:
        """Takes a step as `who`; False: it was refused, and then nothing changed."""
        was, points = self.statuses(), self.hub.state()["points"]
        answer = self.hub.act_as(who).post(f"/states/{state_id}/{step}", **body)
        now = self.statuses()
        if answer.status_code != 200:
            assert answer.status_code in (403, 409), answer.text
            assert now == was, f"DS1: a refused {step} changed a state"
            return False
        starts, ends = STEPS[step]
        assert was[state_id] in starts and now[state_id] in ends, f"DS1: {step} led from {was[state_id]} to {now[state_id]}"
        if step in ("send", "release"):
            shown = [p for p in points if p["effect"] == "stops"]
            assert not shown or self.shows_another_state(state_id, was), f"DS5: {step} with {[p['title'] for p in shown]}"
        return True

    def shows_another_state(self, state_id: str, was: dict[str, str]) -> bool:
        """The open points on the page are those of the state that collects."""
        return any(status == "collecting" for other, status in was.items() if other != state_id)

    @there("collecting")
    @rule(who=PEOPLE, later=st.sampled_from([False, False, True]), clear=st.booleans())
    def send(self, who, later, clear):
        """`clear`: what can be cleared is cleared first, so that the sequences get as far as a release."""
        if clear:
            self.match_private()
            self.accept_points()
        state_id = self.state_in("collecting")
        if self.take("send", state_id, who, effective_on=TOMORROW if later else None):
            self.sent[state_id] = (who, self.loads(state_id))

    @there("waiting")
    @rule(who=PEOPLE)
    def release(self, who):
        state_id = self.state_in("waiting")
        self.decided(state_id, who, self.take("release", state_id, who))

    @there("failed")
    @rule(who=PEOPLE)
    def retry(self, who):
        state_id = self.state_in("failed")
        self.decided(state_id, who, self.take("retry", state_id, who))

    def decided(self, state_id: str, who: Principal, done: bool) -> None:
        sender = self.sent[state_id][0]
        assert not done or sender.user_id != who.user_id or who.approves_own, f"DS4: {who.name} released what they sent"

    @precondition(lambda self: self.state_in("collecting") and not self.state_in(*SENT))
    @rule(how=st.sampled_from(["works", "works", "fails", "worker dies"]), take_back=st.booleans(), clear=st.sampled_from([True, True, False]),
          who=st.sampled_from([ALONE, CARL, APPROVER]))
    def send_and_release(self, how, take_back, clear, who):
        """The usual way in one step, so that many sequences have a released state to go on from."""
        self.send(APPROVER, later=False, clear=clear)
        self.now = self.statuses()
        if self.state_in("waiting"):
            self.release(who)
            self.now = self.statuses()
        if self.state_in("applying"):
            self.worker(how)
            self.now = self.statuses()
        if take_back and self.state_in("failed"):
            self.stop("take-back", APPROVER)

    @there(*SENT)
    @rule(step=st.sampled_from(["take-back", "send-back"]), who=PEOPLE)
    def stop(self, step, who):
        state_id = self.state_in(*SENT)
        failed = self.statuses()[state_id] == "failed"
        done = self.take(step, state_id, who, reason="Check it")
        assert done or not failed, "DS6: a failed state could not go back to collecting"

    @there("applying")
    @rule(how=st.sampled_from(["works", "works", "fails", "worker dies"]))
    def worker(self, how):
        state_id = self.state_in("applying")
        if how == "worker dies":
            self.lose_job()
        elif how == "fails":
            with patch.object(steps, "_put_in_use", side_effect=RuntimeError("disk full")), suppress(RuntimeError):
                self.hub.work()
        else:
            self.hub.work()
        status = self.statuses()[state_id]
        assert status in ("in_use", "failed"), f"DS7: the state is {status} after its job"
        if status == "in_use":
            self.before.append(self.expected)
            self.expected = self.data()

    def lose_job(self) -> None:
        with transaction(self.hub.dsn) as s:
            s.execute(text("UPDATE jobs SET status = 'failed'"))
        with patch.object(steps, "ORPHAN_AFTER_MINUTES", 0):
            steps.fail_interrupted(self.hub.dsn)

    @there("scheduled")
    @rule()
    def the_day_comes(self):
        scheduled = self.state_in("scheduled")
        steps.start_due(self.hub.dsn, date.fromisoformat(TOMORROW))
        assert self.statuses()[scheduled] == "applying", "DS7: a scheduled state did not start on its day"

    # --- going back ---

    @there("in_use")
    @rule(who=PEOPLE)
    def ask_to_go_back(self, who):
        if self.take("go-back", self.state_in("in_use"), who, reason="Wrong file"):
            self.asked_by = who.user_id

    @there("in_use")
    @rule()
    def go_back(self):
        """Asked for and approved in one step, for the same reason."""
        if not self.asked_by:
            self.ask_to_go_back(CARL)
        if self.asked_by:
            self.approve_going_back(ALONE)

    @precondition(lambda self: self.asked_by)
    @rule(who=PEOPLE)
    def approve_going_back(self, who):
        if self.take("go-back/approve", self.state_in("in_use"), who):
            assert who.user_id != self.asked_by or who.approves_own, f"DS4: {who.name} approved what they asked for"
            self.expected, self.asked_by = self.before.pop(), ""

    @precondition(lambda self: self.asked_by)
    @rule(step=st.sampled_from(["go-back/refuse", "go-back/withdraw"]), who=PEOPLE)
    def stay(self, step, who):
        assert self.take(step, self.state_in("in_use"), who, reason="It is right")
        self.asked_by = ""

    # --- the rules ---

    @invariant()
    def ds1_one_state_of_each(self):
        self.now = self.statuses()
        now = list(self.now.values())
        assert now.count("collecting") <= 1 and now.count("in_use") <= 1 and sum(now.count(s) for s in SENT) <= 1, f"DS1: {now}"

    @invariant()
    def ds2_data_changes_only_by_a_release(self):
        now = self.data()
        changed = [table for table in now if now[table] != self.expected[table]]
        assert not changed, f"DS2: {changed} changed without a release"

    @invariant()
    def ds3_a_sent_state_keeps_its_loads(self):
        if state_id := self.state_in(*SENT):
            assert self.loads(state_id) == self.sent[state_id][1], "DS3: the loads of a sent state changed"


def test_data_states(pg):
    # A failing sequence is shown as it was found: making it shorter takes minutes with this much Postgres in each step.
    run_state_machine_as_test(lambda: StatesMachine(pg), settings=settings(settings.get_profile("state-models"), phases=[Phase.generate]))
