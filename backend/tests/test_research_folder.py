"""Research folders (spec 2026-12-27-research-folder): order, approvals, checks and export, through the API on real Postgres.
The study, the company and every number are invented."""

from __future__ import annotations

import copy
import io
import json
import os
import zipfile
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.api.routers import research_folders as router
from arp.domains.data_hub import company_figures
from arp.domains.data_hub.filing_figures import FilingFigures
from arp.domains.rd_lab.research_folder import folder as order
from arp.domains.rd_lab.research_folder.contents import Question
from arp.domains.rd_lab.research_folder.folder import STEPS, NotNow, ResearchFolder
from arp.domains.rd_lab.research_folder.rules import numbers_in
from arp.domains.rd_lab.research_folder.store import ResearchFolderStore

DSN = os.environ.get("ARP_TEST_POSTGRES_DSN")
needs_postgres = pytest.mark.skipif(not DSN, reason="needs ARP_TEST_POSTGRES_DSN")
ANA = Principal(user_id="ana", name="Ana", role="analyst")
PIA = Principal(user_id="pia", name="Pia", role="approver")

QUOTE = "Cable makers pass on 90 percent of a higher copper price after one year."
FIGURES = {"unit": "EUR m", "revenue": 1000, "material_cost": 400, "other_cost": 450, "depreciation": 50, "capex": 50,
           "working_capital": 200, "tax_rate_pct": 25}  # fmt: skip
EFFECT = {"cause": "copper price", "line": "material_cost", "change": 30, "unit": "pct", "pass_through_pct": [60, 90],
          "basis": "evidence", "source": "pass-through"}  # fmt: skip


def contents(**changes) -> dict:
    whole = {
        "question": {"question": "What does copper 30 % dearer do to a cable maker?", "companies": ["Cable Co"], "plan": "One study, one company."},
        "sources": {"sources": [{"id": "study", "title": "Copper and cables", "year": 2020, "url": "https://example.org/a", "text": f"Results. {QUOTE} End."}]},
        "findings": {"findings": [{"id": "pass-through", "source_id": "study", "cause": "copper price", "effect": "selling price", "direction": "up",
                                   "size": 90, "unit": "percent", "method": "panel regression", "quote": QUOTE}]},
        "assumptions": {"cases": [{"company": "Cable Co", "valuation": {"figures": FIGURES, "revenue_growth_pct": [0], "wacc_pct": 8, "effects": [EFFECT]}}]},
        "check": {"checked_with": "second model", "companies": [{"company": "Cable Co", "enterprise_value": 937.5, "value_change": -157.0}]},
        "report": {"text": "Copper 30 % dearer lowers the value by 16.75 %, if 90 percent is passed on.", "limits": ["One study only."]},
    }  # fmt: skip
    return copy.deepcopy(whole | changes)


@pytest.fixture
def api(_pg_schema):
    signed_in = {"user": PIA}
    app.dependency_overrides[router.store] = lambda: ResearchFolderStore(DSN)
    app.dependency_overrides[current_user] = lambda: signed_in["user"]
    client = TestClient(app)
    client.signed_in = signed_in
    yield client
    app.dependency_overrides.clear()


def version_of(view: dict, step: str) -> int:
    return next((s["record"]["version"] for s in view["steps"] if s["step"] == step and s["record"]), 0)


def states(view: dict) -> dict[str, str]:
    return {s["step"]: s["state"] for s in view["steps"]}


def fill(api, path: str, until: str, **changes) -> dict:
    """Writes and approves every step up to and with `until`; the last one is left as it was saved."""
    for step in STEPS[: STEPS.index(until) + 1]:
        view = api.get(path).json()
        body = {"version": version_of(view, step)}
        if step == "calculation":
            answer = api.post(f"{path}/calculate", json=body)
        else:
            answer = api.put(f"{path}/steps/{step}", json={**body, "content": contents(**changes)[step]})
        assert answer.status_code == 200, answer.text
        if step in order.APPROVED_BY_A_PERSON and step != until:
            assert api.post(f"{path}/steps/{step}/approve", json={"version": version_of(answer.json(), step)}).status_code == 200
    return answer.json()


@pytest.fixture
def path(api) -> str:
    return "/api/research-folders/" + api.post("/api/research-folders", json={"title": "Kupferpreis & Kabel"}).json()["folder_id"]


@needs_postgres
def test_a_question_goes_through_all_seven_steps_and_out_as_a_folder(api, path):  # AC-1, AC-9
    view = fill(api, path, "report")
    assert states(view) == dict.fromkeys(STEPS, "done") | {"report": "to_approve"}
    answer = view["steps"][STEPS.index("calculation")]["record"]["content"]["results"][0]["answer"]
    assert answer["value_change_pct"] == pytest.approx(-16.75, abs=0.005)
    done = api.post(f"{path}/steps/report/approve", json={"version": 1}).json()
    assert done["next_step"] is None and done["steps"][-1]["record"]["approval"]["by"] == "pia"

    archive = zipfile.ZipFile(io.BytesIO(api.get(f"{path}/export").content))
    folder_id = path.rsplit("/", 1)[1]
    assert folder_id.startswith("kupferpreis-kabel-")
    assert sorted(archive.namelist()) == sorted(f"{folder_id}/{p}" for p in (
        "README.md", "1-question/question.json", "2-sources/sources.json", "3-findings/findings.json", "4-assumptions/assumptions.json",
        "5-calculation/calculation.json", "6-check/check.json", "7-report/report.json", "7-report/report.md"))
    source = json.loads(archive.read(f"{folder_id}/2-sources/sources.json"))["content"]["sources"][0]
    assert source["url"] == "https://example.org/a" and "text" not in source
    assert "| 7-report | done | 1 | pia |" in archive.read(f"{folder_id}/README.md").decode()


@needs_postgres
def test_a_step_waits_for_the_one_before_and_for_its_approval(api, path):  # AC-2, AC-3
    early = api.put(f"{path}/steps/findings", json={"version": 0, "content": contents()["findings"]})
    assert early.status_code == 409 and "question is empty" in early.json()["detail"]
    fill(api, path, "sources")
    waiting = api.put(f"{path}/steps/findings", json={"version": 0, "content": contents()["findings"]})
    assert waiting.status_code == 409 and "sources is to approve" in waiting.json()["detail"]
    api.signed_in["user"] = ANA
    assert api.post(f"{path}/steps/sources/approve", json={"version": 1}).status_code == 403


@needs_postgres
def test_a_change_makes_later_steps_outdated_and_takes_the_approval_away(api, path):  # AC-4
    fill(api, path, "report")
    changed = api.put(f"{path}/steps/sources", json={"version": 1, "content": contents()["sources"]}).json()
    assert states(changed) == dict.fromkeys(STEPS, "outdated") | {"question": "done", "sources": "to_approve"}
    assert api.post(f"{path}/steps/sources/approve", json={"version": 1}).status_code == 409  # the version that was replaced
    assert api.put(f"{path}/steps/sources", json={"version": 1, "content": contents()["sources"]}).status_code == 409


@needs_postgres
def test_a_report_may_cite_a_number_from_a_note_but_not_from_an_unquoted_page(api, path):  # AC-36
    whole = contents()["assumptions"]
    quote = "Copper surcharges were 36.7 million."
    whole["cases"][0] |= {"notes": ["Copper cost of about $329.9m is derived from the surcharges."],
                          "filing": {"title": "10-K", "url": "https://example.org/k", "text": f"{quote} Rent was 71.3 million.", "quotes": [quote]}}
    fill(api, path, "check", assumptions=whole)
    refused = api.put(f"{path}/steps/report", json={"version": 0, "content": {"text": "Copper costs 329.9, surcharges 36.7, rent 71.3.", "limits": ["One company."]}})
    assert refused.status_code == 422 and refused.json()["detail"] == "the report states 71.3, which is not in the folder"


@pytest.mark.parametrize(("text", "numbers"), [
    ("In 2015 and 2019 it rose by .35 (0,4 before)", {2015, 2019, 0.35, 0.4}), ("1,234.5 of 2,412,486 | (380) | 12.5%.", {1234.5, 2412486, 380, 12.5}), ("CO2, Q3 and 1.2.3", set()),
])
def test_the_numbers_a_text_states(text, numbers):  # AC-5
    assert numbers_in(text) == numbers


@needs_postgres
def test_a_report_cites_no_number_that_nobody_checked(api, path):  # AC-38
    whole = contents()
    whole["question"]["plan"] = "Read 61.1 studies."
    whole["findings"]["left_out"] = ["s1-2: the quote does not state 44.4"]
    whole["findings"]["findings"][0]["method"] = "panel of 71.3 firms"
    whole["check"] |= {"remarks": ["Perhaps 82.2 %."], "counter_evidence": [{"claim": "Only 93.3 %.", "url": "https://example.org/b"}]}
    fill(api, path, "check", **whole)
    text = "61.1, 44.4, 71.3, 82.2 and 93.3, but 90 and 16.75 %."
    refused = api.put(f"{path}/steps/report", json={"version": 0, "content": {"text": text, "limits": ["Thin."]}})
    assert refused.status_code == 422 and refused.json()["detail"].count("which is not in the folder") == 5
    assert not any(f"states {n}," in refused.json()["detail"] for n in ("90", "16.75"))


@needs_postgres
@pytest.mark.parametrize(("step", "change", "message"), [
    ("findings", {"quote": "Cable makers pass on every higher copper price at once."}, "does not stand in study"),
    ("findings", {"size": 80}, "does not state 80"),
    ("findings", {"size": 9}, "does not state 9"),  # a part of 90 is another number
    ("findings", {"quote": "Cable makers pass on 90 percent of a higher copper price after a year."}, "does not stand in study"),
    ("findings", {"source_id": "other"}, "no approved source other"),
    ("assumptions", {"source": "a-study"}, "names no finding"),
    ("report", {"text": "The value falls by 21 %."}, "states 21"),
    ("report", {"limits": ["It could also fall by 55.5 %."]}, "states 55.5"),
])  # fmt: skip
def test_what_the_folder_does_not_prove_is_refused(api, path, step, change, message):  # AC-5, AC-6, AC-8
    wrong = contents()[step]
    target = {"findings": lambda: wrong["findings"][0], "assumptions": lambda: wrong["cases"][0]["valuation"]["effects"][0], "report": lambda: wrong}
    target[step]().update(change)
    fill(api, path, STEPS[STEPS.index(step) - 1])
    if STEPS[STEPS.index(step) - 1] in order.APPROVED_BY_A_PERSON:
        api.post(f"{path}/steps/{STEPS[STEPS.index(step) - 1]}/approve", json={"version": 1})
    refused = api.put(f"{path}/steps/{step}", json={"version": 0, "content": wrong})
    assert refused.status_code == 422 and message in refused.json()["detail"]
    assert states(api.get(path).json())[step] == "empty"


@needs_postgres
@pytest.mark.parametrize("wrong", [{"companies": [{"company": "Cable Co", "enterprise_value": 937.5, "value_change": -100}]}, {"objections": ["The study is old."]}])
def test_a_second_result_that_differs_or_an_objection_stops_the_report(api, path, wrong):  # AC-7
    stopped = fill(api, path, "check", check=contents()["check"] | wrong)
    assert states(stopped)["check"] == "problem" and stopped["next_step"] == "check"
    assert stopped["steps"][STEPS.index("check")]["record"]["problems"]
    assert api.put(f"{path}/steps/report", json={"version": 0, "content": contents()["report"]}).status_code == 409


@needs_postgres
def test_an_overruled_objection_stays_in_the_folder_and_opens_the_report(api, path):  # AC-34
    fill(api, path, "check", check=contents()["check"] | {"objections": ["The study is old."]})
    body = {"version": 1, "problem": "Objection: The study is old.", "reason": "Nothing newer exists."}
    assert api.post(f"{path}/check/overrule", json=body | {"reason": " "}).status_code == 422
    assert api.post(f"{path}/check/overrule", json=body | {"version": 0}).status_code == 409
    view = api.post(f"{path}/check/overrule", json=body).json()
    (kept,) = view["steps"][STEPS.index("check")]["record"]["overruled"]
    assert (kept["objection"], kept["reason"]) == ("The study is old.", "Nothing newer exists.") and view["next_step"] == "report"
    files = zipfile.ZipFile(io.BytesIO(api.get(f"{path}/export").content))
    assert "Nothing newer exists." in files.read(next(n for n in files.namelist() if n.endswith("check.json"))).decode()


@needs_postgres
def test_the_checker_does_not_get_the_result(api, path):  # AC-7
    fill(api, path, "assumptions")
    assert api.get(f"{path}/check-brief").status_code == 409
    api.post(f"{path}/steps/assumptions/approve", json={"version": 1})
    api.post(f"{path}/calculate", json={"version": 0})
    brief = api.get(f"{path}/check-brief").json()
    assert set(brief) == {"question", "sources", "findings", "assumptions"} and "value_change" not in json.dumps(brief)


@needs_postgres
def test_the_calculation_is_not_written_by_hand_and_an_unknown_folder_is_404(api, path):
    assert api.put(f"{path}/steps/calculation", json={"version": 0, "content": {}}).status_code == 422
    assert api.get("/api/research-folders/none").status_code == 404
    assert path.rsplit("/", 1)[1] in {line["folder_id"] for line in api.get("/api/research-folders").json()}


@settings(max_examples=200, deadline=None)
@given(st.lists(st.tuples(st.sampled_from(["write", "approve"]), st.sampled_from(STEPS)), max_size=40))
def test_after_any_actions_a_done_step_rests_on_done_steps(actions):  # AC-10
    now, text = datetime.now(UTC), Question(question="q", companies=["c"], plan="p")
    folder = ResearchFolder(folder_id="f", title="t", created_by="ana", created_at=now)
    for action, step in actions:
        version = folder.steps[step].version if step in folder.steps else 0
        try:
            if action == "write":
                order.refuse_unless_current(folder, step, version)
                order.write(folder, step, text, [], "ana", now)
            else:
                order.approve(folder, step, version, "pia", now)
        except NotNow:
            continue
    for step in STEPS:
        if order.state_of(folder, step) == "done":
            assert all(order.state_of(folder, s) in ("done", "to_approve") for s in order.steps_before(step))
            assert (folder.steps[step].approval is not None) == (step in order.APPROVED_BY_A_PERSON)


@needs_postgres
def test_figures_from_a_person_keep_the_approved_sources(api, path):  # AC-21
    fill(api, path, "report")
    given = {"company": "Cable Co", "figures": FIGURES | {"revenue": 1100}, "source": "Annual report 2025, page 3"}
    view = api.put(f"{path}/figures", json=given).json()
    assert states(view) == dict.fromkeys(STEPS, "outdated") | dict.fromkeys(("question", "sources", "findings"), "done")
    again = api.put(f"{path}/figures", json=given | {"source": "Page 4"}).json()
    assert [g["source"] for g in again["steps"][0]["record"]["content"]["figures"]] == ["Page 4"]
    assert api.put(f"{path}/figures", json=given | {"company": "Other Co"}).status_code == 422


@needs_postgres
def test_figures_for_an_outdated_step_do_not_make_it_current(api, path):  # AC-21
    fill(api, path, "findings")
    api.put(f"{path}/steps/question", json={"version": 1, "content": contents()["question"] | {"question": "Another question?"}})
    view = api.put(f"{path}/figures", json={"company": "Cable Co", "figures": FIGURES, "source": "Page 3"}).json()
    assert states(view)["sources"] == states(view)["findings"] == "outdated"


@needs_postgres
def test_figures_wait_until_the_agent_stops(api, path):  # AC-21
    fill(api, path, "findings")
    ResearchFolderStore(DSN).begin_run(path.rsplit("/", 1)[1], "ana")
    answer = api.put(f"{path}/figures", json={"company": "Cable Co", "figures": FIGURES, "source": "Page 3"})
    assert answer.status_code == 409 and "wait until it stops" in answer.json()["detail"]


@needs_postgres
def test_the_list_says_what_each_folder_waits_for(api, path):  # AC-22
    def line() -> dict:
        return next(f for f in api.get("/api/research-folders").json() if path.endswith(f["folder_id"]))

    assert (line()["question"], line()["companies"], line()["next_step"], line()["next_state"]) == ("", 0, "question", "empty")
    fill(api, path, "sources")
    assert (line()["companies"], line()["next_step"], line()["next_state"]) == (1, "sources", "to_approve")


@needs_postgres
def test_a_person_sees_before_the_start_if_the_sec_has_the_figures(api, monkeypatch):  # AC-23
    async def found(_dsn, _facts, company, _today):
        if company == "Silent Co":
            raise httpx.ConnectError("no answer")
        if company != "Cable Co":
            raise company_figures.NoFigures(f"ARP knows no company named {company}.")
        return FilingFigures(fiscal_year=2025, period_end="2025-12-31", missing=["material_cost"])

    monkeypatch.setattr(router, "require_dsn", lambda _: DSN)
    app.dependency_overrides[router.get_xbrl_source] = lambda: None
    monkeypatch.setattr(router.data_hub, "newest_filing_figures", found)

    def ask(company: str) -> httpx.Response:
        return api.get("/api/research-folders/filing-year", params={"company": company})

    assert ask("Cable Co").json() == {"company": "Cable Co", "period_end": "2025-12-31", "missing": ["material_cost"]}
    assert (ask("Other Co").status_code, ask("Other Co").json()["detail"]) == (422, "ARP knows no company named Other Co.")
    assert ask("Silent Co").status_code == 503
