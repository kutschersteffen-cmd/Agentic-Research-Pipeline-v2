"""Sending, releasing and going back (spec `data-hub`, decisions 22 to 25)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from threading import Event
from uuid import UUID

import pytest

from arp.db.change_journal import recording
from arp.db.models import Company
from arp.db.session import transaction
from arp.domains.data_hub.changes import merge_companies, undo_change
from arp.domains.data_hub.states import apply, steps
from arp.domains.data_hub.states.matching import match, set_aside
from arp.domains.data_hub.states.store import BEING_WRITTEN, Refused
from arp.schemas.portfolio import DataPointObservation
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore
from tests.data_hub_helpers import ALONE, ANALYST, APPROVER, FUND, NEW, OLD, SAP, SIEMENS, data_hub, esg_file, holdings_file, isin
from tests.postgres_helpers import registry_id

TODAY = datetime.now(UTC).date()
TOMORROW = (TODAY + timedelta(days=1)).isoformat()
MASTER = f"issuer_id,issuer_name,isin,nace_code\nISS_SIE,Siemens,{SIEMENS},27.11\nISS_NEW,Money Corp,{FUND},\n".encode()
SCOPE1 = "climate_scope1_tco2e"


@pytest.fixture
def hub(pg):
    with data_hub(pg) as hub:
        yield hub


def both(siemens: float = 70) -> bytes:
    rows = [(SIEMENS, "Siemens", siemens), (SAP, "SAP", 100 - siemens)]
    return holdings_file(P1=rows, P2=rows)


def load_everything(hub) -> str:
    hub.act_as(APPROVER).load(MASTER, "security_master", as_of=None)
    hub.act_as(ANALYST).load(holdings_file(P1=[(SIEMENS, "Siemens", 70), (FUND, "Money", 30)], P2=[(SAP, "SAP", 99), (None, "cash", 1)]))
    hub.load(esg_file(c_siemens=5, ISS_NEW=7), "esg", as_of="2026-11")
    hub.load(f"index,ISIN,Name,Weight (%)\nIX,{SAP},SAP,100\n".encode(), "index")
    return hub.new_id()


def positions(hub) -> dict:
    rows = hub.client.get("/api/portfolio/positions", params={"portfolio_id": "P1"}).json()
    return rows


def test_a_second_person_releases_what_was_sent(hub):
    hub.load(both())
    state_id, before = hub.new_id(), hub.in_use()
    sent = hub.step(state_id, "send", note="Month end")
    assert (sent["status"], sent["prepared_by"], sent["sent_note"], sent["counts"]["positions"]) == ("waiting", "Ann", "Month end", 4)
    hub.step(state_id, "take-back")
    hub.step(state_id, "send", APPROVER)
    refused = hub.act_as(APPROVER).post(f"/states/{state_id}/release")
    assert (refused.status_code, refused.json()["detail"]) == (403, "A second person has to release this.")
    hub.step(state_id, "take-back")
    hub.step(state_id, "send")
    assert hub.step(state_id, "release", APPROVER)["status"] == "applying"
    assert hub.in_use() == before
    hub.work()
    state = hub.state()
    assert (state["in_use"]["name"], state["in_use"]["released_by"], state["in_use"]["status"]) == ("State of 30 Nov 2026", "Bea", "in_use")
    assert state["new"] is None and state["waiting"] is None and state["steps"]["release"]["text"] == "In use"
    assert {row[2:5] for row in hub.in_use()["holdings"]} >= {(NEW, SIEMENS, 70.0), (NEW, SAP, 30.0), (OLD, SIEMENS, 60.0)}
    assert hub.get(f"/states/{state_id}/compare")["portfolios"][0]["as_of_before"] == OLD  # stored at the release


def test_one_person_alone_may_release(hub):
    hub.load(both())
    state_id = hub.new_id()
    hub.step(state_id, "send", ALONE)
    hub.step(state_id, "release", ALONE)
    hub.work()
    assert hub.state()["in_use"]["state_id"] == state_id


def test_going_back_restores_everything_and_the_same_files_can_be_released_again(hub):
    before = hub.in_use()
    state_id = hub.release(load_everything(hub))
    released, loads = hub.in_use(), hub.state()["in_use"]["loads"]
    changed = {name for name in before if before[name] != released[name]}
    assert changed == {"holdings", "securities", "resolutions", "values", "master", "sectors"}
    assert dict.fromkeys(row[0] for row in released["values"]) == {str(hub.siemens): None, registry_id(hub.dsn, "ISS_NEW"): None}
    assert ("index", "IX", NEW, SAP, 100.0) in {row[:5] for row in released["holdings"]}

    asked = hub.step(state_id, "go-back", reason="Wrong file")
    assert (asked["status"], asked["going_back"]["reason"]) == ("in_use", "Wrong file")
    hub.step(state_id, "go-back/approve", APPROVER)
    assert hub.in_use() == before
    state = hub.state()
    assert state["in_use"]["state_id"] == "start" and state["new"]["state_id"] == state_id
    assert {load["load_id"] for load in state["new"]["loads"]} == {load["load_id"] for load in loads}
    store = PostgresPortfolioStore(hub.dsn)
    assert [e["status"] for e in store.list_governance_events() if e.get("kind") == "esg"] == ["ok", "taken_back"]
    assert len(store.list_revisions("portfolio", "P1", NEW)) == 1
    with transaction(hub.dsn) as s:
        assert "Money Corp" in s.scalars(Company.__table__.select().with_only_columns(Company.name)).all()  # AC-115

    hub.release(state_id)
    assert hub.in_use() == released


def test_the_state_before_is_in_use_again(hub):
    hub.load(both(65))
    first = hub.release()
    data = hub.in_use()
    hub.load(both(75), as_of="2026-12-15")
    second = hub.release()
    assert [s["state_id"] for s in hub.get("/states")["states"]] == [second, first]
    hub.step(second, "go-back", reason="No")
    hub.step(second, "go-back/approve", APPROVER)
    assert hub.in_use() == data and hub.state()["in_use"]["state_id"] == first


def test_a_left_out_value_is_not_released(hub):
    PostgresPortfolioStore(hub.dsn).append_observation(DataPointObservation(
        company_id="c_siemens", field_id=SCOPE1, field_name="Scope 1", value=18.2, period="2026-10", source="internal_api"))  # fmt: skip
    [load] = hub.load(esg_file(c_siemens=1.8), "esg", as_of="2026-11")
    [jump] = hub.get(f"/loads/{load['load_id']}")["jumps"]
    assert (jump["before"], jump["now"]) == (18.2, 1.8)
    hub.post(f"/loads/{load['load_id']}/jumps", company_id="c_siemens", field_id=SCOPE1, keep=False)
    hub.release()
    assert PostgresPortfolioStore(hub.dsn).latest_observation("c_siemens", SCOPE1).value == 18.2


def test_a_failed_release_changes_nothing_and_can_be_tried_again(hub, monkeypatch):
    state_id, before = load_everything(hub), hub.in_use()
    hub.step(state_id, "send")
    hub.step(state_id, "release", APPROVER)
    with monkeypatch.context() as patched:
        patched.setattr(apply, "ingest_esg", lambda *a, **k: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            hub.work()
    state = hub.state()["waiting"]
    assert state["status"] == "failed" and "ZeroDivisionError" in state["error"] and hub.in_use() == before
    hub.step(state_id, "retry", APPROVER)
    hub.work()
    assert hub.state()["in_use"]["state_id"] == state_id


def test_a_failed_or_interrupted_release_goes_back_to_collecting(hub, monkeypatch):
    hub.load(both())
    state_id = hub.new_id()
    hub.step(state_id, "send")
    hub.step(state_id, "release", APPROVER)
    assert steps.fail_interrupted(hub.dsn) == 0  # its job is queued
    monkeypatch.setattr(steps, "ORPHAN_AFTER_MINUTES", 0)
    monkeypatch.setattr(steps, "has_active_job", lambda *a: False)
    assert steps.fail_interrupted(hub.dsn) == 1
    assert hub.state()["waiting"]["error"] == steps.STOPPED
    assert len(hub.step(state_id, "take-back")["loads"]) == 2
    hub.work()  # the late job finds a state that collects
    assert hub.state()["new"]["state_id"] == state_id and hub.state()["in_use"]["state_id"] == "start"


def test_a_state_can_wait_for_its_day(hub):
    hub.load(both())
    state_id = hub.new_id()
    assert hub.post(f"/states/{state_id}/send", effective_on=TODAY.isoformat()).status_code == 422
    hub.step(state_id, "send", effective_on=TOMORROW)
    assert hub.step(state_id, "release", APPROVER)["status"] == "scheduled"
    assert steps.start_due(hub.dsn, TODAY) == []
    hub.step(state_id, "take-back")
    assert steps.start_due(hub.dsn, date.fromisoformat(TOMORROW)) == []
    hub.step(state_id, "send", effective_on=TOMORROW)
    hub.step(state_id, "release", APPROVER)
    assert steps.start_due(hub.dsn, date.fromisoformat(TOMORROW)) == [state_id]
    hub.work()
    assert hub.state()["in_use"]["state_id"] == state_id


def test_a_scheduled_state_that_lost_a_match_fails(hub):
    rows = [(SIEMENS, "Siemens", 60), (isin(5), "Private", 40)]
    hub.load(holdings_file(P1=rows, P2=rows))
    with transaction(hub.dsn) as s, recording(s, "match", "Matched Private", ANALYST, {"security_id": isin(5), "company_ids": [hub.sap]}) as change:
        match(s, isin(5), hub.sap, "Ann")
        change_id = change.change_id
    state_id, before = hub.new_id(), hub.in_use()
    hub.step(state_id, "send", effective_on=TOMORROW)
    hub.step(state_id, "release", APPROVER)
    with transaction(hub.dsn) as s:
        undo_change(s, change_id, ANALYST)
    steps.start_due(hub.dsn, date.fromisoformat(TOMORROW))
    hub.work()
    assert (hub.state()["waiting"]["status"], hub.state()["waiting"]["error"]) == ("failed", "1 points stop the release.")
    assert hub.in_use() == before


def test_sent_back_with_a_reason(hub):
    hub.load(both())
    state_id = hub.new_id()
    hub.step(state_id, "send")
    [other] = hub.load(holdings_file(P1=[(SAP, "SAP", 100)]))
    assert hub.new_id() != state_id
    assert hub.act_as(APPROVER).post(f"/states/{state_id}/send-back", reason=" ").status_code == 422
    state = hub.step(state_id, "send-back", APPROVER, reason="Check P1")
    assert (state["status"], state["returned"]["reason"], state["returned"]["by"]) == ("collecting", "Check P1", "Bea")
    assert hub.new_id() == state_id and other["load_id"] in {load["load_id"] for load in state["loads"]} and len(state["loads"]) == 2
    assert hub.act_as(APPROVER).post(f"/states/{state_id}/release").json()["detail"] == "The state has changed. Load the page again."


def test_what_stops_sending(hub):
    hub.load(holdings_file(P1=[(SIEMENS, "Siemens", 100)]))
    state_id = hub.new_id()
    refused = hub.post(f"/states/{state_id}/send")
    assert (refused.status_code, refused.json()["detail"]) == (409, "1 points stop the release.")
    hub.load(both(), replace=True)
    hub.step(state_id, "send")
    hub.load(both())
    assert hub.post(f"/states/{hub.new_id()}/send").json()["detail"] == "State of 30 Nov 2026 waits for release. Take it back first."


def test_asking_to_go_back(hub):
    def ask(state_id):
        return hub.act_as(ANALYST).post(f"/states/{state_id}/go-back", reason="Wrong")

    assert ask("start").json()["detail"] == "There is no earlier state."
    hub.load(both())
    assert ask(hub.new_id()).json()["detail"] == "There is no earlier state."
    state_id = hub.release()
    hub.load(both(50))
    waiting = hub.new_id()
    hub.step(waiting, "send")
    assert ask(state_id).json()["detail"] == "State of 30 Nov 2026 waits for release. Take it back first."
    hub.step(waiting, "take-back")
    assert ask(state_id).status_code == 200
    assert ask(state_id).json()["detail"] == "Going back is already asked for."
    assert hub.post(f"/states/{waiting}/send").json()["detail"] == "Going back to the data loaded before the first release is waiting for a decision."
    assert hub.step(state_id, "go-back/withdraw")["going_back"] is None
    assert ask(state_id).status_code == 200
    assert hub.step(state_id, "go-back/refuse", APPROVER, reason="It is right")["going_back"] is None
    hub.step(state_id, "go-back", APPROVER, reason="Wrong")
    assert hub.act_as(APPROVER).post(f"/states/{state_id}/go-back/approve").status_code == 403


def test_a_later_merge_is_in_the_way(hub):
    hub.load(both())
    state_id = hub.release()
    siemens_ag = hub.add_company("Siemens AG", "c_siemens_ag")
    with transaction(hub.dsn) as s:
        change = merge_companies(s, siemens_ag, hub.siemens, ANALYST)
        change_id, title = change.change_id, change.title
    hub.step(state_id, "go-back", reason="Wrong")
    refused = hub.act_as(APPROVER).post(f"/states/{state_id}/go-back/approve")
    assert (refused.status_code, refused.json()["detail"]["message"]) == (409, "1 later changes are in the way.")
    assert (hub.state()["in_use"]["state_id"], hub.state()["in_use"]["error"]) == (state_id, title)
    with transaction(hub.dsn) as s:
        undo_change(s, change_id, ANALYST)
    hub.step(state_id, "go-back/approve", APPROVER)
    assert hub.state()["in_use"]["state_id"] == "start"


def test_nobody_decides_whose_a_security_is_while_a_release_is_written(hub, monkeypatch):
    """Both at once: the release has read the companies and writes; a match, a merge or an undo would be overwritten."""
    hub.load(both())
    state_id = hub.new_id()
    hub.step(state_id, "send")
    hub.step(state_id, "release", APPROVER)
    with transaction(hub.dsn) as s, recording(s, "match", "Matched Fund", ANALYST) as earlier:
        match(s, FUND, UUID(hub.siemens), "Ann")
        earlier_id = earlier.change_id
    reading_done, go_on, write = Event(), Event(), steps.write_state

    def slow_write(*args):
        reading_done.set()
        assert go_on.wait(20)
        return write(*args)

    monkeypatch.setattr(steps, "write_state", slow_write)
    decisions = [
        lambda s: match(s, SIEMENS, UUID(hub.sap), "Ann"), lambda s: set_aside(s, [SIEMENS], "Ann"),
        lambda s: merge_companies(s, UUID(hub.sap), UUID(hub.siemens), ANALYST), lambda s: undo_change(s, earlier_id, ANALYST),
    ]  # fmt: skip
    with ThreadPoolExecutor(1) as pool:
        released = pool.submit(hub.work)
        assert reading_done.wait(20)
        try:
            for decide in decisions:
                with pytest.raises(Refused, match=BEING_WRITTEN), transaction(hub.dsn) as s:
                    decide(s)
            merged = hub.client.post("/api/data-hub/companies/merge", json={"keep": hub.sap, "drop": hub.siemens})
            assert (merged.status_code, merged.json()["detail"]) == (409, BEING_WRITTEN)
        finally:
            go_on.set()
        released.result(20)
    assert hub.get(f"/states/{state_id}")["status"] == "in_use"
    with transaction(hub.dsn) as s:
        match(s, SIEMENS, UUID(hub.sap), "Ann")
    assert {str(row[-1]) for row in hub.in_use()["holdings"] if row[3] == SIEMENS} == {hub.sap}


def test_a_release_waits_for_a_match_that_is_being_saved(hub):
    hub.load(both())
    state_id = hub.new_id()
    hub.step(state_id, "send")
    hub.step(state_id, "release", APPROVER)
    with ThreadPoolExecutor(1) as pool:
        with transaction(hub.dsn) as s:
            match(s, SIEMENS, UUID(hub.sap), "Ann")
            released = pool.submit(hub.work)
            with pytest.raises(TimeoutError):
                released.result(1)
        released.result(20)
    assert {str(row[-1]) for row in hub.in_use()["holdings"] if row[3] == SIEMENS} == {hub.sap}


def test_a_state_is_never_older_than_what_people_see(hub):
    """AC-120: P1 comes with an older day than the one in use; the older day shows on its load."""
    hub.load(both())
    hub.release()
    older = "2026-11-15"
    hub.load(holdings_file(P1=[(SIEMENS, "Siemens", 60), (SAP, "SAP", 40)]), as_of=older)
    new = hub.state()["new"]
    assert (new["name"], new["as_of"], [load["as_of"] for load in new["loads"]]) == ("State of 30 Nov 2026", NEW, [older])
    state_id = hub.release()
    assert (hub.state()["in_use"]["name"], hub.state()["in_use"]["as_of"]) == ("State of 30 Nov 2026", NEW)
    hub.load(both(), as_of="2026-12-15")
    hub.release()
    assert [state["as_of"] for state in hub.get("/states")["states"]] == ["2026-12-15", NEW, NEW]
    assert hub.get(f"/states/{state_id}")["as_of"] == NEW
