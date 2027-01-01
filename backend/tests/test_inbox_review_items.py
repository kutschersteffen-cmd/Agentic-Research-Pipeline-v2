"""Inbox tasks made of review items: decide, second person, take back (spec home-inbox-tasks)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest

from arp.api.inbox.model import OpenTask, Place
from arp.api.inbox.review import _quote
from arp.db.runs import RunStore
from arp.extraction.run_outputs import _fields
from arp.review.analytics import monthly_totals
from arp.schemas.common import CompanyRef, RunManifest
from tests.test_review_decide import (  # noqa: F401  (env is a fixture)
    ALICE,
    APPROVE,
    BOB,
    CAROL,
    CORRECT,
    DAVE,
    FIELD,
    HELD,
    KEY,
    client,
    decide,
    env,
    rows,
)

pytestmark = pytest.mark.usefixtures("pg")

TASK = "values:ext1"
THEME = "theme:thm1"


def _get(who, path, **params):
    r = client(who).get(f"/api/inbox{path}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def _part(who, task=TASK, key=KEY):
    return _get(who, "/part", task=task, key=key)


def _post(who, verb, *, task=TASK, key=KEY, etag=None, **body):
    etag = etag or _part(who, task, key)["etag"]
    return client(who).post("/api/inbox/decisions", json={"task": task, "key": key, "verb": verb, "etag": etag, **body})


def _reopen(who, task=TASK, key=KEY, at=None):
    return client(who).post("/api/inbox/reopen", json={"task": task, "key": key, "at": at})


def _facts(part):
    return {f["label"]: f["value"] for f in part["facts"]}


def _ids(who, side):
    return [t["id"] for t in _get(who, "")[side]]


def _high_risk(env):  # noqa: F811
    schema = env[0].get_input("ext1", "schema")
    schema["fields"][0]["high_risk"] = True
    env[0].put_input("ext1", "schema", schema)


def test_a_value_is_one_task_with_its_part(env):  # noqa: F811
    task = next(t for t in _get(ALICE, "")["you"] if t["id"] == TASK)
    assert (task["workspace"], task["open"], task["unit"], task["href"]) == ("Argus View", 1, ["value", "values"], "#/argus/review/ext1")
    assert task["about"] == "Acme"
    detail = _get(ALICE, "/task", id=TASK)
    assert (detail["columns"], [p["status"] for p in detail["parts"]]) == (["Company", "Field", "Value"], ["open"])
    part = _part(ALICE)
    assert [b["verb"] for b in part["buttons"]] == ["approve", "change", "reject"]
    assert _facts(part)["Company"] == "Acme"
    assert part["quotes"][0]["title"]


def test_a_quote_names_the_file_it_stands_in():
    cited = {"quote": "Net sales 5", "doc_type": "10-K", "company_id": "ACME", "source_filename": "a b.pdf", "page": 3}
    assert _quote(cited, "Page 3").model_dump() == {"text": "Net sales 5", "place": "Page 3", "src": "/api/documents/ACME/10-K/a%20b.pdf/raw", "title": "a b.pdf", "page": 3}


def test_a_task_names_the_company_with_the_most_open_parts_and_counts_the_others():
    here, waiting = Place(), Place(waiting=True)
    task = OpenTask(id="values:r", title="T", why="W", workspace="Argus View", href="#", places=[here, here, here, waiting, here], names=["Beta", "Acme", "Acme", "Gamma", ""])
    assert task.task(waiting=False).about == "Acme and 1 more"
    assert task.task(waiting=True).about == "Gamma"
    assert OpenTask(id="run:r", title="T", why="W", workspace="Argus View", href="#", places=[here]).task(waiting=False).about == ""


def test_a_value_is_read_without_the_rest_of_its_run(env, monkeypatch):  # noqa: F811
    def whole_run(*_):
        raise AssertionError("one value reads its whole run")

    env[0].append_result("ext1", {**env[0].read_results("ext1")[0], "_key": "C1"})  # as a run stores it: under its company
    expected = _part(ALICE)
    for read in ("read_results", "read_review_queue", "read_restatements"):
        monkeypatch.setattr(RunStore, read, whole_run)
    assert _part(ALICE) == expected
    assert _facts(expected)["Company"] == "Acme" and expected["quotes"]


def test_approve_then_open_again(env):  # noqa: F811
    out = _post(ALICE, "approve").json()
    assert (out["label"], out["reopen"], out["waiting"], out["note"]) == ("Approved", True, False, None)
    assert out["at"] == rows(env[0])[-1]["decided_at"]
    decided = _part(ALICE)
    assert decided["buttons"] == [] and decided["decided"] == {"label": "Approved", "reason": "", "reopen": True, "at": out["at"]}
    assert _part(BOB)["decided"]["reopen"] is False
    assert _reopen(BOB, at=out["at"]).status_code == 403
    assert _reopen(ALICE, at=out["at"]).status_code == 204
    assert _part(ALICE)["decided"] is None and TASK in _ids(ALICE, "you")
    assert _reopen(ALICE, at=out["at"]).status_code == 409  # a second click on Undo
    assert _reopen(ALICE).status_code == 403  # nothing of theirs is left
    assert len(rows(env[0])) == 2


def test_the_second_click_on_undo_is_refused(env):  # AC-14b  # noqa: F811
    at = _post(CAROL, "approve").json()["at"]
    assert decide(CAROL, {"decision": "reject", "reason_code": "wrong_value"}).status_code == 200
    r = _reopen(CAROL, at=at)
    assert (r.status_code, r.json()["detail"]) == (409, "This changed in the meantime. Check it again.")
    assert len(rows(env[0])) == 2


def test_a_change_needs_a_reason_and_a_sentence_from_the_report(env):  # noqa: F811
    assert _post(ALICE, "change", value="1100").json()["detail"] == "Write a reason"
    assert _post(ALICE, "change", value="", reason="r").status_code == 422
    assert _post(ALICE, "change", value="abc", reason="r").json()["detail"] == "Enter a number"
    quote = {"value": "1100", "reason": "Wrong column"}
    assert "Copy it exactly" in _post(ALICE, "change", quote="Not there", **quote).json()["detail"]
    assert "not in the quoted sentence" in _post(ALICE, "change", quote="Scope 2  500  400", **quote).json()["detail"]
    out = _post(ALICE, "change", quote="Scope 1  1,234  1,100", **quote)
    assert out.status_code == 200 and out.json()["label"] == "Changed", out.text
    assert _part(ALICE)["decided"]["reason"].endswith("Wrong column")


def test_a_change_can_cite_what_the_critical_review_quotes(env):  # noqa: F811
    cited = {"doc_id": "d1", "doc_type": "sustainability_report", "grounded": True, "char_start": 0}
    check = {"check_id": "critical_review", "layer": 5, "outcome": "fail", "severity": "warn", "detail": "Critical review: The year before.",
             "citations": [cited | {"quote": "Scope 1  1,234  1,100"}]}
    key = "ISS1:f1:2023-12-31"
    env[0].append_review_item("ext1", {
        "item_key": key, "issuer_key": "ISS1", "company_id": "C1", "name": "Acme", "field_id": "f1", "period_end": "2023-12-31",
        "field": FIELD | {"period_end": "2023-12-31", "citations": [cited | {"quote": "Scope 2  500  400"}], "checks": [check]}})
    assert [q["place"].startswith("Critical review, ") for q in _part(ALICE, key=key)["quotes"]] == [False, True]
    assert "not in the quoted sentence" in _post(ALICE, "change", key=key, value="77", reason="Wrong column").json()["detail"]
    out = _post(ALICE, "change", key=key, value="1100", reason="Wrong column")
    assert out.status_code == 200, out.text
    assert rows(env[0])[-1]["correction_citation"]["quote"] == "Scope 1  1,234  1,100"


def test_a_second_person_confirms_the_correction_they_see(env):  # AC-10e  # noqa: F811
    env[2].second_review_sample_rate = 1.0
    out = _post(ALICE, "change", value="1100", reason="Wrong column", quote="Scope 1  1,234  1,100").json()
    assert (out["waiting"], out["note"], out["reopen"]) == (True, "A second person confirms.", True)
    assert TASK in _ids(ALICE, "waiting") and TASK not in _ids(ALICE, "you")
    part = _part(BOB)
    assert _facts(part)["Changed to"].startswith("1,100") and "First decision" not in _facts(part)
    assert {"title": "Reason for the change", "lines": ["Wrong column"]} in part["sections"]
    assert _post(BOB, "approve").json()["label"] == "Approved"
    first, second = rows(env[0])
    assert (second["step"], second["decision"], second["corrected_value"]["value"]) == ("second", "correct", 1100)


def test_an_amount_reads_in_millions_with_its_currency(env):  # AC-67, AC-96, spec nine-medium-ux-findings  # noqa: F811
    rs = env[0]
    item = next(i for i in rs.read_review_queue("ext1") if i["item_key"] == KEY)
    rs.append_review_item("ext1", {**item, "field": {**item["field"], "value": 30734, "unit": "$ In millions", "canonical_unit": "USD"}})
    env[2].second_review_sample_rate = 1.0
    assert _facts(_part(ALICE))["Value"] == "30,734 USD m"
    out = _post(ALICE, "change", value="1100", reason="Wrong column", quote="Scope 1  1,234  1,100")
    assert out.status_code == 200, out.text
    assert _facts(_part(BOB))["Changed to"] == "1,100 USD m"


@pytest.mark.parametrize(("country", "text"), [("US", "257 USD m"), ("United States", "257 USD m"), ("CA", "257 $ m"), (None, "257 $ m")])
def test_a_bare_dollar_is_usd_for_a_company_in_the_united_states(env, country, text):  # AC-68, AC-69, spec nine-medium-ux-findings  # noqa: F811
    rs = env[0]
    rs.save_companies("ext1", [CompanyRef(company_id="C1", name="Acme", country=country)])
    item = next(i for i in rs.read_review_queue("ext1") if i["item_key"] == KEY)
    rs.append_review_item("ext1", {**item, "field": {**item["field"], "value": 257, "unit": "$ millions"}})
    assert _facts(_part(ALICE))["Value"] == text
    listed = client(ALICE).get("/api/review/items", params={"run_id": "ext1"}).json()["items"]
    assert next(i for i in listed if i["item_key"] == KEY)["currency"] == text.removesuffix(" m").split(" ", 1)[1]


def test_a_second_person_sees_the_first_decision(env):  # noqa: F811
    env[2].second_review_sample_rate = 1.0
    assert _post(ALICE, "approve").json()["waiting"] is True
    assert _facts(_part(BOB))["First decision"] == "Approved"
    out = _post(BOB, "reject", reason="No").json()
    assert (out["waiting"], out["note"]) == (True, "Two people disagree. A third person decides.")
    assert _part(ALICE)["note"] == out["note"]
    assert _post(DAVE, "approve").json()["waiting"] is False


def test_an_analyst_decides_a_high_risk_field_blind(env):  # AC-10f  # noqa: F811
    _high_risk(env)
    assert decide(ALICE, {**CORRECT, "comment": "Wrong column"}).json()["state"] == "first_done"
    part = _part(BOB)
    assert not {"Changed to", "First decision"} & set(_facts(part))
    assert "Reason for the change" not in [s["title"] for s in part["sections"]]


def test_withdraw_takes_the_waiting_first_decision_back(env):  # noqa: F811
    env[2].second_review_sample_rate = 1.0
    _post(ALICE, "approve")
    assert client(BOB).post("/api/inbox/withdraw", json={"task": TASK}).status_code == 409
    assert client(ALICE).post("/api/inbox/withdraw", json={"task": TASK}).status_code == 204
    assert TASK in _ids(ALICE, "you") and TASK not in _ids(ALICE, "waiting")


def test_a_decision_since_the_part_was_read_is_409(env):  # AC-28  # noqa: F811
    etag = _part(ALICE)["etag"]
    assert decide(BOB, APPROVE).status_code == 200
    assert _post(ALICE, "approve", etag=etag).status_code == 409
    assert len(rows(env[0])) == 1


def test_two_people_at_once_store_one_decision(env, monkeypatch):  # AC-28c  # noqa: F811
    from arp.api.inbox import review

    etag, http, plain, other = _part(ALICE)["etag"], client(ALICE), review._plain_decision, []
    pool = ThreadPoolExecutor(1)

    def meanwhile(*args):  # the etag was compared, nothing is written yet
        if not other:
            other.append(pool.submit(http.post, "/api/inbox/decisions", json={"task": TASK, "key": KEY, "verb": "approve", "etag": etag}))
            with pytest.raises(TimeoutError):
                other[0].result(0.5)  # it waits for the lock
        return plain(*args)

    monkeypatch.setattr(review, "_plain_decision", meanwhile)
    assert _post(ALICE, "approve", etag=etag).status_code == 200
    assert other[0].result(20).status_code == 409
    assert len(rows(env[0])) == 1


def test_a_theme_answer_is_changed_and_listed_in_done(env):  # noqa: F811
    part = _part(ALICE, THEME, "C1:a1")
    assert [b["label"] for b in part["buttons"]] == ["Belongs", "Does not belong"]  # ARP proposes no answer
    body = {"task": THEME, "key": "C1:a1", "reason": "Builds them", "value": "Belongs"}
    assert _post(ALICE, "change", **body).json()["detail"] == "Choose the share of business"
    assert _post(ALICE, "change", share="Large", **body).json()["label"] == "Changed"
    [row] = _get(ALICE, "/done")["rows"]
    assert (row["task"], row["label"], row["reason"], row["reopen"]) == (THEME, "Changed", "Belongs. Builds them", True)
    assert _get(BOB, "/done")["rows"] == []
    assert _reopen(ALICE, THEME, "C1:a1", row["at"]).status_code == 204
    assert _get(ALICE, "/done")["rows"] == []


def test_an_unknown_task_or_part_is_404(env):  # noqa: F811
    http = client(ALICE)
    for path, params in (("/task", {"id": "values:nope"}), ("/task", {"id": "nope"}), ("/part", {"task": TASK, "key": "nope"})):
        assert http.get(f"/api/inbox{path}", params=params).status_code == 404


def test_the_export_and_the_totals_forget_a_decision_taken_back(env):  # AC-15c, AC-30  # noqa: F811
    def status():
        return next(_fields(env[0], "ext1"))[-1]  # the `review_status` of the export's first row

    month, undecided = f"{datetime.now(UTC):%Y-%m}", status()
    _post(ALICE, "approve")
    assert status() == "approve"
    before = monthly_totals(env[0], month)
    _reopen(ALICE)
    assert status() == undecided
    assert monthly_totals(env[0], month) == before


def test_company_identity_takes_a_typed_lei(env):  # noqa: F811
    task = "items:identity:idn1"
    assert _part(ALICE, task, "C1")["title"] == "Acme"
    out = _post(ALICE, "change", task=task, key="C1", value="529900T8BM49AURSDO55", reason="From the register")
    assert out.status_code == 200, out.text
    assert rows(env[0], "idn1")[0]["corrected_value"] == {"resolved_lei": "529900T8BM49AURSDO55"}


def test_a_new_value_against_an_accepted_one_keeps_or_takes(env):  # noqa: F811
    item = env[0].read_review_queue("ext1")[0] | {"item_key": "conflict:1", "kind": "conflict", "new_value": 1234, "accepted": {"value": 1000, "fact_id": "f"}}
    env[0].append_review_item("ext1", item)
    part = _part(ALICE, key="conflict:1")
    assert (_facts(part)["Value now"], [b["label"] for b in part["buttons"]]) == ("1,000", ["Take the new value", "Keep the old value"])
    assert _post(ALICE, "reject", key="conflict:1").json()["label"] == "Kept"
    assert "1,234" in _get(ALICE, "/task", id=TASK)["parts"][0]["cells"][2]


def test_a_found_report_names_its_year(env):  # noqa: F811
    env[0].save_manifest(RunManifest(run_id="disc1", run_type="discovery"))
    env[0].append_review_item("disc1", {"item_key": "discovered:a:1", "company_id": "a", "name": "Acme", "url": "https://example.com/a.pdf", "doc_type": "annual",
                                       "reporting_year": 2025, "page_count": 1200, "reason_codes": ["company_not_found"]})
    facts = _facts(_part(ALICE, "items:discovered_document:disc1", "discovered:a:1"))
    assert (facts["Year"], facts["Pages"]) == ("2025", "1,200")


def test_a_report_held_back_waits_for_an_approver(env):  # noqa: F811
    task = "items:quarantined_document:ext1"
    part = _part(ALICE, task, HELD)
    assert (part["title"], part["buttons"]) == ("SR 2024", [])
    assert _facts(part)["Type"] == "Sustainability report" and "“Approver”" in part["note"]
    assert _part(CAROL, task, HELD)["buttons"]
