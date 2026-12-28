"""The watch over a finished research folder (spec 2026-12-27-thesis-watch, AC-1 to AC-14). The model and the SEC are faked; the company
and every number are invented."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.api.routers import research_folders as router
from arp.domains.data_hub import company_figures
from arp.domains.rd_lab.research_folder import watch_run
from arp.domains.rd_lab.research_folder.export import as_zip
from arp.domains.rd_lab.research_folder.folder import NotNow, state_of, watch_phase
from arp.domains.rd_lab.research_folder.watch import Reading, WatchItem, WatchReport, WatchRun, state_of_reading
from arp.domains.rd_lab.research_folder.watch_agent import _TABLE_SCALE, NumberDraft, WatchTools, _number_fault, _scales
from arp.ingestion.edgar import FilingSearch, SecFiling
from tests.test_research_folder_agent import (  # noqa: F401 - store is a fixture
    ANSWERS,
    DSN,
    EFFECT,
    FIGURES,
    Model,
    asked,
    go_to,
    needs_postgres,
    store,
    tools,
)

pytestmark = needs_postgres
SALES = "Revenues | $ | 2,412,486  |  |  | $ | 1,995,074  |"
DEBT, CASH = "Total debt | 3,050,410  |  |  | 1,285,666  |", "Cash and cash equivalents | $ | 380,706  |  |  | $ | 389,887  |"
TAX = "We recognized income tax expense representing an effective tax rate of 11.6%."
PASSED = "Copper pass-through pricing had a $65.6 million favorable impact on revenues."
VOLUME = "Higher sales volume contributed $168.3 million in revenues."
TEXT = "\n".join(["Quarterly report", SALES, DEBT, CASH, TAX, PASSED, VOLUME, "On July 1 we agreed to acquire a revenue business."])


def number(role, value, row, scale="thousands"):
    return {"role": role, "label": role, "value": value, "scale": scale, "row": row}


def reading(item, quote, *numbers, verdict="silent", **more):
    return {"item": item, "verdict": verdict, "announced": False, "summary": "As reported", "why": "It moved.", "quote": quote, "numbers": list(numbers)} | more


READINGS = [
    reading("c1-e1", PASSED, verdict="holds", summary="+65.6 m from copper pricing"), reading("c1-volume", VOLUME, verdict="holds"),
    reading("c1-growth", SALES, number("now", 2412486, SALES), number("before", 1995074, SALES)),
    reading("c1-debt", DEBT, number("debt", 3050410, DEBT), number("cash", 380706, CASH)),
    reading("c1-tax", TAX, number("rate", 11.6, TAX, "percent")),
]  # fmt: skip


def changed(item, **changes):
    return [r | changes if r["item"] == item else r for r in READINGS]


def answer(readings):
    return {"readings": readings}


def report(accession="q3", filed="2026-10-29", **more) -> WatchReport:
    return WatchReport(**{"accession": accession, "company": "Cable Co", "form": "10-Q", "period_end": "2026-09-27", "filed_at": filed,
                          "url": f"https://example.org/{accession}"} | more)


def watch_tools(model: Model, *reports: WatchReport, text: str = TEXT) -> WatchTools:
    async def find(company, since):
        return list(reports)

    async def load(url):
        return text

    return WatchTools(model=model, model_name="writer", find=find, text=load)


async def finished(store) -> str:  # noqa: F811
    async def figures(company):
        return FIGURES.model_copy(update={"net_debt": 905.7, "tax_rate_pct": 11}), []

    case = ANSWERS["CaseDraft"] | {"revenue_growth_pct": [3], "effects": [EFFECT | {"pass_through_pct": [85, 95]}]}
    folder = await go_to(store, asked(store), "report", tools(Model(CaseDraft=case, ReportDraft={"text": "It falls.", "limits": ["Thin."]}), figures=figures))
    store.approve(folder.folder_id, "report", 1, "pia")
    return folder.folder_id


async def read(store, folder_id, model, *reports, **more):  # noqa: F811
    store.start_watch(folder_id, "ana")
    await watch_run.run(DSN, folder_id, watch_tools(model, *reports, **more))
    return store.get(folder_id)


def states(folder, at=-1) -> dict[str, str]:
    items = {i.id: i for i in folder.watch.items}
    return {key: state_of_reading(items[key], r) for key, r in folder.watch.reports[at].readings.items()}


@pytest.fixture
def client(store, monkeypatch):  # noqa: F811
    app.dependency_overrides[router.store] = lambda: store

    def as_(user_id, role):
        app.dependency_overrides[current_user] = lambda: Principal(user_id=user_id, name=user_id, role=role)
        return TestClient(app)

    yield as_
    app.dependency_overrides.clear()


async def test_the_watched_assumptions_follow_from_step_4(store):  # AC-1, AC-2  # noqa: F811
    folder_id = asked(store)
    with pytest.raises(NotNow, match="starts when the report is approved"):
        store.start_watch(folder_id, "ana")
    folder = store.start_watch(folder_id := await finished(store), "ana")
    assert [(i.id, i.assumed, i.low, i.high) for i in folder.watch.items] == [
        ("c1-e1", "85 % in year 1, then 95 %", None, None), ("c1-volume", "No change in volume", None, None), ("c1-growth", "3 % in year 1", -7, 13),
        ("c1-debt", "905.7 USD m", -25, 25), ("c1-tax", "11 %", 1, 21)]
    with pytest.raises(NotNow, match="being read"):
        store.start_watch(folder_id, "ana")


async def test_only_reports_after_the_one_behind_the_figures_count(monkeypatch):  # AC-3
    def filed(form, day):
        return SecFiling(accession=day, form=form, filed_at=day, report_date=day, items="", url=f"https://example.org/{day}")

    class Filings:
        async def search_filings(self, cik, forms, *, filed_from):
            assert cik == "0001" and "10-Q" in forms and filed_from < "2026-01-01"
            return FilingSearch(filings=[filed("10-Q", "2026-07-30"), filed("10-Q", "2026-04-30"), filed("10-K", "2026-02-20"), filed("10-Q", "2025-10-30")], truncated=False)

    monkeypatch.setattr(company_figures, "_sec_number", lambda dsn, company: "0001")
    found = await company_figures.reports_since(DSN, Filings(), "Cable Co", date(2026, 12, 27))
    assert [f.filed_at for f in found] == ["2026-04-30", "2026-07-30"]
    with pytest.raises(company_figures.NoFigures, match="no annual report"):
        await company_figures.reports_since(DSN, Filings(), "Cable Co", date(2026, 1, 5))


async def test_a_company_without_reports_is_named(store):  # AC-3  # noqa: F811
    async def none(company, since):
        raise company_figures.NoFigures(f"{company} has no SEC number in ARP.")

    store.start_watch(folder_id := await finished(store), "ana")
    await watch_run.run(DSN, folder_id, WatchTools(model=Model(), model_name="writer", find=none, text=None))
    watch = store.get(folder_id).watch
    assert watch.not_watched == ["Cable Co has no SEC number in ARP."] and watch.run.message == "No new reports read."


async def test_code_calculates_from_the_copied_numbers(store):  # AC-4  # noqa: F811
    folder = await read(store, await finished(store), Model(ReadingsDraft=answer(READINGS)), report())
    read_, = folder.watch.reports
    assert {k: round(r.value, 1) for k, r in read_.readings.items() if r.value is not None} == {"c1-growth": 20.9, "c1-debt": 194.8, "c1-tax": 11.6}
    assert states(folder) == {"c1-e1": "holds", "c1-volume": "holds", "c1-growth": "against", "c1-debt": "against", "c1-tax": "holds"}
    assert read_.left_out == [] and folder.watch.unread == [] and folder.watch.run.message == "1 new report read."


@pytest.mark.parametrize(("kind", "given", "state"), [
    ("growth", {"value": 13}, "holds"), ("growth", {"value": 13.1}, "against"), ("growth", {"value": 3, "announced": True}, "early"),
    ("growth", {"value": 20, "announced": True}, "against"), ("growth", {}, "silent"), ("growth", {"verdict": "against"}, "silent"),
    ("judged", {"verdict": "against", "announced": True}, "against"), ("judged", {"verdict": "holds", "announced": True}, "early"), ("judged", {}, "silent"),
])  # fmt: skip
def test_the_state_of_a_reading(kind, given, state):  # AC-5
    item = WatchItem(id="a", company="Cable Co", name="n", assumed="3 %", kind=kind, low=-7, high=13)
    assert state_of_reading(item, Reading(**{"verdict": "silent", "summary": "s"} | given)) == state


@pytest.mark.parametrize(("item", "change", "fault"), [
    ("c1-e1", {"quote": "Every cost is passed on."}, "the quote does not stand in the report"),
    ("c1-tax", {"numbers": [number("rate", 12.6, TAX, "percent")]}, "does not state 12.6"),
    ("c1-tax", {"numbers": [number("rate", 11.6, "The tax rate was 11.6 of all.", "percent")]}, "this row does not stand"),
    ("c1-tax", {"numbers": [number("rate", 11.6, TAX)]}, "wrong scale"),
    ("c1-debt", {"numbers": [number("debt", 3050410, DEBT)]}, "it takes these numbers: debt, cash"),
    ("c1-volume", {"summary": "Volume +99.9 m"}, "no passage of the report states 99.9"),
])  # fmt: skip
async def test_a_wrong_reading_goes_back_and_is_then_left_out(store, item, change, fault):  # AC-6  # noqa: F811
    folder_id = await finished(store)
    mended = Model(ReadingsDraft=[answer(changed(item, **change)), answer(READINGS)])
    folder = await read(store, folder_id, mended, report())
    assert len(folder.watch.reports[0].readings) == 5 and fault in mended.prompts("ReadingsDraft")[1]
    stubborn = Model(ReadingsDraft=answer(changed(item, **change)))
    folder = await read(store, folder_id, stubborn, report(), report("k", "2027-02-20"))
    (left_out,) = folder.watch.reports[1].left_out
    assert fault in left_out and len(folder.watch.reports[1].readings) == 4 and len(stubborn.prompts("ReadingsDraft")) == 3


async def test_a_person_decides_once_per_report(store, client):  # AC-7, AC-8  # noqa: F811
    model, calm = Model(ReadingsDraft=answer(READINGS)), Model(ReadingsDraft=answer([READINGS[0]]))
    folder_id = await finished(store)
    await read(store, folder_id, model, report())
    url, body = f"/api/research-folders/{folder_id}/watch/decision", {"choice": "keep", "reason": "Copper is not touched.", "reports": ["q3"]}
    view = client("ana", "analyst").get(f"/api/research-folders/{folder_id}").json()
    assert view["watch_phase"] == "decide" and view["watch"]["reports"][0]["cells"]["c1-growth"]["state"] == "against"
    assert client("ana", "analyst").post(url, json=body).status_code == 403
    pia = client("pia", "approver")
    assert pia.post(url, json=body | {"reason": " "}).status_code == 422
    assert pia.post(url, json=body | {"reports": ["q2"]}).status_code == 409
    kept = pia.post(url, json=body).json()
    assert kept["watch_phase"] == "holds" and [d["by"] for d in kept["watch"]["decisions"]] == ["pia"]
    assert next(f for f in pia.get("/api/research-folders").json() if f["folder_id"] == folder_id)["watch_phase"] == "holds"

    folder_id = await finished(store)
    await read(store, folder_id, model, report("q2", "2026-07-30"))
    folder = await read(store, folder_id, calm, report("q2", "2026-07-30"), report())
    assert [r.accession for r in folder.watch.reports] == ["q2", "q3"] and watch_phase(folder) == "holds"


async def test_changing_the_assumptions_opens_step_4(store):  # AC-9  # noqa: F811
    folder_id = await finished(store)
    await read(store, folder_id, Model(ReadingsDraft=answer(READINGS)), report())
    folder = store.decide(folder_id, "change", "The company bought another one.", ["q3"], "pia")
    assert [state_of(folder, s) for s in ("findings", "assumptions", "calculation", "report")] == ["done", "to_approve", "outdated", "outdated"]
    assert folder.steps["assumptions"].version == 2 and watch_phase(folder) == "outdated"
    with pytest.raises(NotNow, match="the assumptions changed"):
        store.decide(folder_id, "keep", "No.", ["q3"], "pia")
    store.approve(folder_id, "assumptions", 2, "pia")
    folder = await go_to_report_again(store, folder_id)
    assert watch_phase(folder) == "outdated"
    watch = store.start_watch(folder_id, "ana").watch
    assert (watch.assumptions_version, watch.reports, [d.choice for d in watch.decisions]) == (2, [], ["change"])


async def go_to_report_again(store, folder_id):  # noqa: F811
    from tests.test_research_folder_agent import go

    folder = await go(store, folder_id, tools(Model(ReportDraft={"text": "It falls.", "limits": ["Thin."]})))
    return store.approve(folder_id, "report", folder.steps["report"].version, "pia")


async def test_an_ended_watch_rests_until_it_is_started_again(store, monkeypatch):  # AC-10, AC-12  # noqa: F811
    looked = []

    async def since(dsn, filings, company, day):
        looked.append(company)
        return [SecFiling(accession="q4", form="10-K", filed_at="2027-02-20", report_date="2026-12-31", items="", url="https://example.org/q4")]

    monkeypatch.setattr(watch_run.data_hub, "reports_since", since)
    folder_id = await finished(store)
    await read(store, folder_id, Model(ReadingsDraft=answer(READINGS)), report())
    store.decide(folder_id, "end", "Done.", ["q3"], "pia")
    monkeypatch.setattr(ResearchOnly := watch_run.ResearchFolderStore, "all", lambda self: [self.get(folder_id)])
    assert ResearchOnly
    await watch_run.look_for_reports(DSN, None)
    assert looked == [] and watch_phase(store.get(folder_id)) == "ended"
    watch = store.start_watch(folder_id, "ana").watch
    assert [r.accession for r in watch.reports] == ["q3"] and [d.choice for d in watch.decisions] == ["end"]
    store.end_watch_run(folder_id, "stopped", "")
    await watch_run.look_for_reports(DSN, None)  # the daily look has no model to call
    folder = store.get(folder_id)
    assert looked == ["Cable Co"] and [f.accession for f in folder.watch.unread] == ["q4"] and watch_phase(folder) == "unread"


async def test_new_limits_change_the_states_without_a_new_reading(store, client):  # AC-11  # noqa: F811
    folder_id = await finished(store)
    await read(store, folder_id, Model(ReadingsDraft=answer(READINGS)), report())
    url, pia = f"/api/research-folders/{folder_id}/watch/limits", client("pia", "approver")
    assert pia.put(url, json={"limits": {"c1-growth": [25, 25]}}).status_code == 422
    view = pia.put(url, json={"limits": {"c1-growth": [0, 25], "c1-volume": [1, 2]}}).json()
    assert view["watch"]["reports"][0]["cells"]["c1-growth"]["state"] == "holds" and view["watch_phase"] == "decide"
    assert next(i for i in view["watch"]["items"] if i["id"] == "c1-volume")["low"] is None
    assert pia.put(url, json={"limits": {"c1-debt": [-25, 200]}}).json()["watch_phase"] == "holds"


async def test_a_lost_or_refused_reading_can_be_started_again(store, monkeypatch):  # AC-13  # noqa: F811
    folder_id = await finished(store)
    model = Model(ReadingsDraft=answer(READINGS))
    first = watch_tools(model, report("q2", "2026-07-30"), report())

    async def second_fails(url):
        if url.endswith("q3"):
            raise httpx.ConnectError("no answer")
        return TEXT

    store.start_watch(folder_id, "ana")
    await watch_run.run(DSN, folder_id, WatchTools(model=model, model_name="writer", find=first.find, text=second_fails))
    folder = store.get(folder_id)
    assert (folder.watch.run.state, folder.watch.run.message) == ("failed", "The SEC did not give a report: no answer")
    assert [r.accession for r in folder.watch.reports] == ["q2"] and [r.accession for r in folder.watch.unread] == ["q3"]

    monkeypatch.setattr(watch_run, "has_active_job", lambda *_: False)
    monkeypatch.setattr(watch_run.ResearchFolderStore, "all", lambda self: [self.get(folder_id)])
    store.start_watch(folder_id, "ana")
    assert watch_run.sweep(DSN) == 0
    old = datetime.now(UTC) - timedelta(hours=2)
    store.edit_watch(folder_id, lambda w: setattr(w, "run", WatchRun(state="running", started_by="ana", started_at=old)))
    assert watch_run.sweep(DSN) == 1 and store.get(folder_id).watch.run.message == watch_run.INTERRUPTED
    folder = await read(store, folder_id, model, report("q2", "2026-07-30"), report())
    assert [r.accession for r in folder.watch.reports] == ["q2", "q3"] and len(model.prompts("ReadingsDraft")) == 2


async def test_the_export_holds_the_watch(store):  # AC-14  # noqa: F811
    folder = await read(store, await finished(store), Model(ReadingsDraft=answer(READINGS)), report())
    with zipfile.ZipFile(io.BytesIO(as_zip(folder))) as archive:
        watch = json.loads(archive.read(f"{folder.folder_id}/8-watch/watch.json"))
    assert watch["reports"][0]["readings"]["c1-growth"]["quote"] == SALES


@pytest.mark.parametrize(("heading", "scale", "fault"), [
    ("(in thousands, except per share data)", "millions", "the report gives it in thousands"), ("(in thousands, except per share data)", "thousands", None),
    ("(Dollars in millions)", "thousands", "the report gives it in millions"), ("Tens of millions of people use it.", "thousands", None),
])
def test_the_scale_of_a_number_is_the_one_the_report_states(heading, scale, fault):  # AC-18
    draft = NumberDraft(role="now", label="Revenue", value=2412486, scale=scale, row=SALES)
    found = _number_fault(draft, TEXT, _scales(_TABLE_SCALE, f"{heading}\n{TEXT}"))
    assert found is None if fault is None else fault in found


def test_a_row_that_names_its_scale_goes_before_the_tables():  # AC-18
    row = "Total debt was $1.2 billion."
    draft = NumberDraft(role="debt", label="Debt", value=1.2, scale="billions", row=row)
    assert _number_fault(draft, row, {"thousands"}) is None
