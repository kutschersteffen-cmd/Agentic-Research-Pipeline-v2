"""Spec theme-lab-values, slice 2: deciding the values, the clear values, the Classification and what a submitted list keeps.
Real Postgres; the extraction is a stand-in that answers from a table by company and key."""

# ruff: noqa: F811  (the fixture `six` is imported and used as an argument)
from __future__ import annotations

import csv
import io
import threading
from types import SimpleNamespace

import pytest

from arp.api.auth import Principal, authorize
from arp.api.main import app
from arp.api.routers import theme_builder as router
from arp.domains.rd_lab.theme_builder import classification as cl
from arp.domains.rd_lab.theme_builder import clear, values, values_decisions, values_review
from arp.domains.rd_lab.theme_builder.ratings import CompanyRating, RatingLink, RatingSource
from arp.domains.rd_lab.theme_builder.values_view import ThemeValueField, ThemeValueRow, ThemeValuesView
from arp.platform.llm.base import LLMUsage
from arp.schemas.common import Citation, DocType
from arp.schemas.datapoints import CheckConfig, ExtractedField, FieldDataType, FieldDefinition, ValueState
from tests.test_theme_builder_api import ANA, BEN, at, env  # noqa: F401  (the fixture)
from tests.test_theme_lab_review import new_run
from tests.test_theme_lab_run_settings import SIX, approve_theme_version, rate_all, six  # noqa: F401  (the fixture)
from tests.test_theme_lab_values_slice1 import execute, start, values_run, view

pytestmark = pytest.mark.usefixtures("pg")
VIEWER = Principal(user_id="vee", name="Vee", role="viewer")


def read_row(field_id: str, value, *, text: str | None = None, grounded: bool = True) -> ExtractedField:
    cites = [Citation(doc_id="d", doc_type=DocType.ANNUAL_REPORT_10K, quote="We make electrolysers.", grounded=grounded, page=3)]
    return ExtractedField(field_id=field_id, field_name=field_id, value=value, raw_value_text=text or str(value), citations=cites, confidence=0.9, grounded=grounded,
                          value_state=ValueState.FOUND)


# What each company states (by key). A is a pure play and plans capacity that the report does not prove; B grows; C invests; D sells; E and F state nothing.
TABLE = {
    "A": {"revenue_pct": (62, None, True), "capacity": (500, "500 MW planned", False)},
    "B": {"revenue_pct": (4, None, True), "revenue_change_pct": (25, None, True)},
    "C": {"capex_pct": (30, None, True), "milestone": ("pilot", None, True)},
    "D": {"stage_commercial": (True, None, True)},
}


@pytest.fixture
def read(six, monkeypatch):
    """A list of six rated companies whose values were read from TABLE; `six` is the lab."""
    async def fake(company, schema, field_ids, **kw):
        found = TABLE.get(company.company_id, {})
        rows = []
        for field_id in field_ids:
            key = next((k for k in found if field_id.endswith(f"_{k}")), None)
            if key is not None:
                value, text, grounded = found[key]
                rows.append(read_row(field_id, value, text=text, grounded=grounded))
        return rows, LLMUsage(), 0.01

    monkeypatch.setattr(values.argus, "read_values", fake)
    rate_all(six)
    start(six)
    execute(six, values_run(six))
    return six


def field_of(lab, key: str) -> str:
    return next(f["field_id"] for f in view(lab)["fields"] if f["key"] == key)


def row_of(lab, company: str, key: str) -> dict:
    field = field_of(lab, key)
    return next(r for r in view(lab)["rows"] if r["company_id"] == company and r["field_id"] == field)


def decide(lab, company: str, key: str, status: int = 200, **body):
    return lab.call("PUT", f"{at(lab.state)}/values/{company}/{field_of(lab, key)}", body, status)


def kinds(lab) -> dict[str, tuple[str, str]]:
    return {c["company_id"]: (c["kind"], c["decided_by"]) for c in lab.call("GET", f"{at(lab.state)}/classification")["companies"]}


def ratings_of(lab) -> dict:
    return lab.call("GET", at(lab.state))["ratings"]


# --- deciding a value ---------------------------------------------------------------------------------------------------------


def test_a_value_is_approved_corrected_and_taken_back_and_counts_for_the_row_as_read(read):  # AC-33, AC-34
    assert row_of(read, "A", "capacity")["status"] == "doubtful" and ratings_of(read)["values_open"] == 1
    approved = decide(read, "A", "capacity", decision="approve", note="Checked in the report")
    assert (approved["decision"]["state"], approved["decision"]["by"], approved["decision"]["note"]) == ("approved", "Ana", "Checked in the report")
    assert approved["decision"]["at"] and ratings_of(read)["values_open"] == 0
    corrected = decide(read, "A", "capacity", decision="correct", value=450)
    assert (corrected["decision"]["state"], corrected["value"], corrected["status"]) == ("corrected", 450.0, "clear")
    undone = decide(read, "A", "capacity", decision=None)
    assert (undone["decision"], undone["status"], undone["value"]) == (None, "doubtful", 500) and ratings_of(read)["values_open"] == 1


def test_a_correction_has_to_fit_the_field_and_a_value_that_is_not_stated_can_be_given_one(read):  # AC-35, AC-36
    assert decide(read, "A", "revenue_pct", status=422, decision="correct", value="much")["detail"] == "This value has to be a number."
    assert row_of(read, "A", "revenue_pct")["decision"] is None
    assert decide(read, "A", "milestone", status=422, decision="correct", value="somewhere")["detail"].startswith("This value has to be one of: lab, pilot")
    fields = read.call("GET", f"{at(read.state)}/values")["fields"]
    choices = {f["key"]: f["allowed_values"] for f in fields}  # what the page offers for the field
    groups = {f["key"]: f["group"] for f in fields}  # the columns of the tab Values stand in the groups of the window "Draft Schema"
    assert (groups["revenue_pct"], groups["milestone"], groups["backlog"]) == ("Business activity", "Early signals", "Growth and orders")
    assert choices["milestone"][:2] == ["lab", "pilot"] and choices["capacity"] == []
    assert decide(read, "A", "backlog", decision="correct", value=1200000)["value"] == 1200000.0
    assert decide(read, "C", "backlog", status=422, decision="approve")["detail"] == "There is no value to decide."
    assert decide(read, "A", "capacity", status=422, decision="correct")["detail"] == "A corrected value needs a value."


def test_a_rejected_value_counts_as_not_stated_and_a_value_read_again_is_open_again(read):
    rejected = decide(read, "A", "revenue_pct", decision="reject")
    assert (rejected["status"], rejected["value"], rejected["decision"]["state"]) == ("not_stated", None, "rejected")
    assert kinds(read)["A"][0] != "pure_play"
    doc = values_decisions.ValueStore(read.dsn).get(read.state["taxonomy_id"])
    stale = next(iter(doc.decisions.values())).model_copy(update={"read_at": "an older reading"})
    assert values_decisions.decision_for(doc, "A", field_of(read, "revenue_pct"), "an older reading") is None
    assert stale.read_at != next(iter(doc.decisions.values())).read_at


def test_a_viewer_decides_nothing_and_nothing_changes_while_the_list_waits(read):  # AC-56, AC-52
    app.dependency_overrides.pop(authorize, None)
    read.user = VIEWER
    field = field_of(read, "capacity")
    read.call("PUT", f"{at(read.state)}/values/A/{field}", {"decision": "approve"}, 403)
    read.call("PUT", f"{at(read.state)}/classification/limits", {"pure_play": 60, "growing": 10}, 403)
    read.call("PUT", f"{at(read.state)}/clear", {"values": [["B", field]], "approved": True}, 403)
    assert view(read)["rows"]
    read.user = ANA
    app.dependency_overrides[authorize] = lambda: ANA


# --- the clear values and the submit -------------------------------------------------------------------------------------------


def test_the_clear_values_are_a_group_of_their_own_and_an_approval_counts_for_the_row_as_read(read):  # AC-39, AC-41
    groups = {g["group"]: g for g in read.call("GET", f"{at(read.state)}/clear")}
    items = {(i["company_id"], i["field_id"].rsplit("_", 1)[-1]) for i in groups["values"]["items"]}
    assert ("A", "pct") in items and ("B", "pct") in items and ("C", "pct") in items and ("D", "commercial") in items
    assert not any(c == "A" and f == "capacity" for c, f in items) and "companies" not in groups["values"]
    one = [groups["values"]["items"][0]["company_id"], groups["values"]["items"][0]["field_id"]]
    after = {g["group"]: g for g in read.call("PUT", f"{at(read.state)}/clear", {"values": [one], "approved": True})}
    assert next(i for i in after["values"]["items"] if [i["company_id"], i["field_id"]] == one)["approved_by"] == "Ana"
    assert read.call("PUT", f"{at(read.state)}/clear", {"values": [["A", field_of(read, "capacity")]], "approved": True}, 422)["detail"] == "The results have changed. Look at them again."
    shown = next(r for r in view(read)["rows"] if [r["company_id"], r["field_id"]] == one)
    assert (shown["decision"]["state"], shown["decision"]["by"], shown["approved_by"]) == ("approved", "Ana", "Ana") and shown["decision"]["at"]  # the group is a decision like the others
    undone = {g["group"]: g for g in read.call("PUT", f"{at(read.state)}/clear", {"values": [one], "approved": False})}
    assert next(i for i in undone["values"]["items"] if [i["company_id"], i["field_id"]] == one)["approved_by"] is None
    assert next(r for r in view(read)["rows"] if [r["company_id"], r["field_id"]] == one)["decision"] is None
    doc = values_decisions.ValueDoc(decisions={values_decisions.pair("A", "f"): values_decisions.StoredDecision(state="approved", by="Ana", at="now", read_at="before")})
    assert values_decisions.decision_for(doc, "A", "f", "before") is not None and values_decisions.decision_for(doc, "A", "f", "after") is None


def test_the_list_is_submitted_only_when_every_value_is_decided_and_every_clear_value_approved(read):  # AC-38, AC-40
    submit = lambda status: read.http.post(f"/api/theme-builder{at(read.state)}/ratings-submit")  # noqa: E731
    clear_companies = [c["company_id"] for g in read.call("GET", f"{at(read.state)}/clear") for c in g.get("companies", [])]
    read.call("PUT", f"{at(read.state)}/clear", {"company_ids": clear_companies, "approved": True})
    assert submit(409).json()["detail"] == "1 value is still to decide under Review."
    waits = lambda: [(t["ratings"]["values_open"], t["ratings"]["clear_open"], t["next_step"], t["next_text"]) for t in (  # noqa: E731
        read.call("GET", at(read.state)), next(t for t in read.call("GET", "/themes") if t["taxonomy_id"] == read.state["taxonomy_id"]))]
    assert waits() == [(1, 6, "review", "Decide 1 value")] * 2
    decide(read, "A", "capacity", decision="approve")
    assert waits() == [(0, 6, "review", "Approve 6 clear results")] * 2
    clear_values = [i for g in read.call("GET", f"{at(read.state)}/clear") for i in g.get("items", [])]
    assert submit(409).json()["detail"] == f"{len(clear_values)} clear results are not approved yet. Approve them under Review."
    pairs = [[i["company_id"], i["field_id"]] for i in clear_values]
    read.call("PUT", f"{at(read.state)}/clear", {"values": pairs, "approved": True})
    assert read.call("POST", f"{at(read.state)}/ratings-submit")["ratings"]["state"] == "in_review"
    assert ratings_of(read)["values_open"] == 0


def test_a_submitted_list_answers_from_its_copy_and_the_export_has_the_kind_and_the_role(read):  # AC-52, AC-55
    read.call("PUT", f"{at(read.state)}/classification/limits", {"pure_play": 50, "growing": 10})
    decide(read, "A", "capacity", decision="approve")
    before = read.call("GET", f"{at(read.state)}/classification")
    read.call("POST", f"{at(read.state)}/ratings-submit")
    same = read.call("GET", f"{at(read.state)}/classification")
    assert same["limits"] == {"pure_play": 50.0, "growing": 10.0} and same["preliminary"] == 0 and all(c["final"] for c in same["companies"])
    assert [(c["company_id"], c["kind"], c["reason"]) for c in same["companies"]] == [(c["company_id"], c["kind"], c["reason"]) for c in before["companies"]]
    assert read.call("PUT", f"{at(read.state)}/classification/limits", {"pure_play": 70, "growing": 30}, 409)["detail"] == "The ratings wait for approval. Take them back before you change one."
    decide(read, "A", "capacity", status=409, decision="reject")
    read.user = BEN
    read.judge(read.state, "ratings-approve")
    exported = read.call("POST", f"{at(read.state)}/export", {"audience": "internal"})["csv"]
    rows = {r["company_id"]: r for r in csv.DictReader(io.StringIO(exported))}
    assert list(rows["A"])[-1] == "kind" and rows["A"]["kind"] == "Pure play" and rows["B"]["kind"] == "Growing" and rows["A"]["role"] in ("Not named", "Makes it")
    rows_csv = read.http.get(f"/api/theme-builder{at(read.state)}/values.csv").text
    lines = list(csv.reader(io.StringIO(rows_csv)))
    assert lines[0] == ["Company", "Activity", "Value", "Result", "Unit", "Period", "Status", "Decided by", "Note", "Quote", "Source", "Page", "Warnings"]  # AC-22 of theme-lab-schema-rules: a column at the end
    assert len(lines) - 1 == len(view(read)["rows"]) and any(line[6] == "Not stated" for line in lines[1:])


def test_a_list_without_values_has_none_and_its_export_has_the_two_columns_empty(six):  # AC-53
    rate_all(six)
    six.call("POST", f"{at(six.state)}/ratings-submit")
    six.user = BEN
    six.judge(six.state, "ratings-approve")
    shown = six.call("GET", f"{at(six.state)}/values")
    classified = six.call("GET", f"{at(six.state)}/classification")
    assert (shown["state"], shown["rows"], classified["state"], classified["companies"]) == ("off", [], "off", [])
    exported = csv.DictReader(io.StringIO(six.call("POST", f"{at(six.state)}/export", {"audience": "internal"})["csv"]))
    first = next(exported)
    assert first["kind"] == "" and first["role"] == ""


def approve_list(lab) -> None:
    lab.call("POST", f"{at(lab.state)}/ratings-submit")
    lab.user = BEN
    lab.judge(lab.state, "ratings-approve")
    lab.user = ANA


def exported_kinds(lab) -> dict[str, str]:
    return {r["company_id"]: r["kind"] for r in csv.DictReader(io.StringIO(lab.call("POST", f"{at(lab.state)}/export", {"audience": "internal"})["csv"]))}


def test_a_value_read_again_from_a_newer_report_is_open_again(read):  # AC-41
    decide(read, "A", "capacity", decision="approve")
    read.approve_clear(at(read.state))
    assert ratings_of(read)["values_open"] == 0 and row_of(read, "A", "revenue_pct")["approved_by"] == "Ana"
    new_run(read, dict.fromkeys("ABCDE", "High"))
    start(read)
    execute(read, values_run(read))
    assert (row_of(read, "A", "capacity")["decision"], row_of(read, "A", "revenue_pct")["decision"]) == (None, None) and ratings_of(read)["values_open"] == 1
    assert ["A", field_of(read, "revenue_pct")] in [[i["company_id"], i["field_id"]] for g in read.call("GET", f"{at(read.state)}/clear") for i in g.get("items", []) if not i["approved_by"]]


def test_the_decisions_count_for_every_version_of_the_theme(read):
    decide(read, "A", "capacity", decision="correct", value=450)
    read.state = approve_theme_version(read, read.state)
    schema = read.call("GET", f"{at(read.state)}/schema-draft")["schema"]
    read.user = BEN
    assert read.http.post(f"/api/extraction/schemas/{schema['schema_id']}/versions/{schema['version']}/release", json={"expected": schema}).status_code == 200
    read.user = ANA
    rate_all(read)
    assert read.state["version"] == 2 and row_of(read, "A", "capacity")["value"] == 450 and ratings_of(read)["values_open"] == 0


def test_an_approved_list_has_its_own_values_again_when_a_later_review_is_cancelled(read):  # AC-54
    decide(read, "A", "capacity", decision="approve")
    approve_list(read)
    approved = exported_kinds(read)
    review = read.call("POST", f"{at(read.state)}/reviews", {"name": "Q1 2027"}, 201)
    decide(read, "A", "revenue_pct", decision="reject")
    assert kinds(read)["A"][0] == "investing"  # live again
    read.call("POST", f"{at(read.state)}/ratings-submit")
    assert kinds(read)["A"][0] == "investing"
    read.call("POST", f"{at(read.state)}/ratings-take-back")
    read.call("POST", f"{at(read.state)}/reviews/{review['review_id']}/cancel")
    assert approved["A"] == "Pure play" and exported_kinds(read) == approved
    assert kinds(read)["A"][0] == "pure_play" and row_of(read, "A", "revenue_pct")["value"] == 62


def test_a_list_is_not_submitted_without_the_copy_of_its_values(read, monkeypatch):
    decide(read, "A", "capacity", decision="approve")
    read.approve_clear(at(read.state))
    with monkeypatch.context() as broken:
        broken.setattr(values_review.SnapshotStore, "save", lambda *_a: (_ for _ in ()).throw(RuntimeError("no database")))
        with pytest.raises(RuntimeError):
            read.http.post(f"/api/theme-builder{at(read.state)}/ratings-submit")
    assert ratings_of(read)["state"] == "draft"


def test_a_decision_during_the_submit_waits_and_is_refused(read, monkeypatch):
    decide(read, "A", "capacity", decision="approve")
    read.approve_clear(at(read.state))
    path, late, take_copy = f"/api/theme-builder{at(read.state)}/values/A/{field_of(read, 'capacity')}", [], router._values_copy
    undo = threading.Thread(target=lambda: late.append(read.http.put(path, json={"decision": None}).status_code))

    def copy(t):
        taken = take_copy(t)
        undo.start()
        undo.join(1)
        return taken

    monkeypatch.setattr(router, "_values_copy", copy)
    assert read.http.post(f"/api/theme-builder{at(read.state)}/ratings-submit").status_code == 200
    undo.join(20)
    assert late == [409]


def test_approving_the_group_does_not_replace_what_somebody_decided_in_the_meantime(read, monkeypatch):
    clear_path, field, now = f"/api/theme-builder{at(read.state)}/clear", field_of(read, "revenue_pct"), router.now_iso
    assert read.http.put(clear_path, json={"values": [["A", field]], "company_ids": ["nobody"], "approved": True}).status_code == 422
    assert row_of(read, "A", "revenue_pct")["decision"] is None  # nothing is stored when a part is refused

    def meanwhile() -> str:
        monkeypatch.setattr(router, "now_iso", now)
        decide(read, "A", "revenue_pct", decision="reject")
        return now()

    monkeypatch.setattr(router, "now_iso", meanwhile)
    assert read.http.put(clear_path, json={"values": [["A", field]], "approved": True}).status_code == 422
    assert row_of(read, "A", "revenue_pct")["decision"]["state"] == "rejected"


# --- the Classification --------------------------------------------------------------------------------------------------------


def test_each_company_gets_the_first_rule_that_fits_and_says_why(read):  # AC-42, AC-49
    shown = {c["company_id"]: c for c in read.call("GET", f"{at(read.state)}/classification")["companies"]}
    assert shown["A"]["kind"] == "pure_play" and shown["A"]["reason"] == "62 % of its revenue comes from the theme. The limit is 50 %."
    assert (shown["B"]["kind"], shown["B"]["decided_by"]) == ("growing", "revenue")
    assert shown["B"]["reason"] == "It sells already. Its revenue from it changed by +25 %. The limit is +10 %."
    assert (shown["C"]["kind"], shown["C"]["decided_by"]) == ("investing", "capex")
    assert shown["C"]["reason"] == "30 % of its CapEx goes into the business, its revenue share is not stated."
    assert (shown["D"]["kind"], shown["D"]["decided_by"]) == ("market", "stage")
    assert (shown["E"]["kind"], shown["E"]["decided_by"], shown["E"]["reason"]) == ("unknown", "nothing", cl.NOTHING)
    assert all(shown["E"][c] is None for c in cl.COLUMNS) and shown["A"]["revenue_share"] == 62 and shown["B"]["revenue_change"] == 25
    assert read.call("GET", f"{at(read.state)}/classification")["stated"]["revenue_share"] == 2


def test_a_rejected_value_changes_the_kind_and_the_limits_are_for_everyone(read):  # AC-43, AC-44, AC-45, AC-46
    decide(read, "A", "revenue_pct", decision="reject")
    assert kinds(read)["A"] == ("investing", "capacity")  # its new capacity is planned
    decide(read, "A", "capacity", decision="correct", value=1450)  # the report still says that it is planned
    a = next(c for c in read.call("GET", f"{at(read.state)}/classification")["companies"] if c["company_id"] == "A")
    assert (a["kind"], a["reason"]) == ("investing", "It plans new capacity: 1,450 planned.")
    decide(read, "C", "capex_pct", decision="reject")
    assert kinds(read)["C"] == ("early", "milestone")
    decide(read, "A", "revenue_pct", decision=None)
    read.call("PUT", f"{at(read.state)}/classification/limits", {"pure_play": 70, "growing": 30})
    assert (kinds(read)["A"], kinds(read)["B"]) == (("investing", "capacity"), ("market", "revenue"))
    read.user = BEN
    assert read.call("GET", f"{at(read.state)}/classification")["limits"] == {"pure_play": 70.0, "growing": 30.0}
    read.call("PUT", f"{at(read.state)}/classification/limits", {"pure_play": 0, "growing": 30}, 422)
    read.call("PUT", f"{at(read.state)}/classification/limits", {"pure_play": 50, "growing": 501}, 422)
    assert read.call("GET", f"{at(read.state)}/classification")["limits"]["pure_play"] == 70.0


def test_a_company_is_final_when_it_and_its_values_and_its_clear_results_are_decided(read):  # AC-51
    shown = read.call("GET", f"{at(read.state)}/classification")
    assert shown["preliminary"] == 6 and not any(c["final"] for c in shown["companies"])
    decide(read, "A", "capacity", decision="approve")
    clear_values = [[i["company_id"], i["field_id"]] for g in read.call("GET", f"{at(read.state)}/clear") for i in g.get("items", []) if i["company_id"] == "A"]
    read.call("PUT", f"{at(read.state)}/clear", {"company_ids": ["A"], "values": clear_values, "approved": True})
    final = {c["company_id"]: c["final"] for c in read.call("GET", f"{at(read.state)}/classification")["companies"]}
    assert final["A"] is True and final["B"] is False


def test_a_company_that_waits_for_a_decision_is_open_and_an_approved_one_is_not():
    waits, left = rating("X", "m").model_copy(update={"decision": "open"}), rating("Y", "m")
    approved = clear.ClearDoc(approvals={"Y": clear.Approval(run_id="r", level="High", by="Ana", at="now")})
    assert (values_review.company_open([waits, left], clear.ClearDoc(), lambda _: False), values_review.company_open([waits, left], approved, lambda _: False)) == ({"X", "Y"}, {"X"})


def test_a_new_version_starts_with_the_limits_of_the_one_before(read):
    store = cl.LimitStore(read.dsn)
    store.put(read.state["taxonomy_id"], 1, cl.Limits(pure_play=60, growing=15))
    assert store.get(read.state["taxonomy_id"], 3) == cl.Limits(pure_play=60, growing=15)
    assert store.get("another", 1) == cl.Limits()


# --- the rules on their own ----------------------------------------------------------------------------------------------------


def test_a_revenue_share_from_the_company_reading_stands_in_for_one_that_is_not_stated():  # AC-47
    assert cl.verdict_of(cl.facts_of({}, 55), cl.Limits()).kind == "pure_play"
    assert cl.verdict_of(cl.facts_of({}, None), cl.Limits()).kind == "unknown"


def test_the_capacity_that_is_planned_is_read_in_one_place():
    text = SimpleNamespace(value=500, text="500 MW planned", unit=None, decision=None)
    assert cl.verdict_of(cl.facts_of({"capacity": text}), cl.Limits()).decided_by == "capacity"  # type: ignore[dict-item]
    assert cl.verdict_of(cl.facts_of({cl.PLANNED_KEY: SimpleNamespace(value=3, text="3 GW", unit="GW", decision=None)}), cl.Limits()).reason == "It plans new capacity: 3 GW."  # type: ignore[dict-item]


SELLS, NO_SALES = "No growth of 10 % or more is stated.", "No sales are stated."
RULES = [  # the values of one activity, and the kind, what decided it and the reason (the table of the spec, from top to bottom)
    ({"revenue_pct": 50, "revenue_change_pct": 90}, "pure_play", "revenue", "50 % of its revenue comes from the theme. The limit is 50 %."),
    ({"revenue_pct": 49.5, "revenue_change_pct": 10, "volume_change_pct": 40, "capex_pct": 90}, "growing", "revenue", "It sells already. Its revenue from it changed by +10 %. The limit is +10 %."),
    ({"stage_commercial": True, "volume_change_pct": 12, "capacity_change_pct": 40}, "growing", "volume", "It sells already. Its volume changed by +12 %. The limit is +10 %."),
    ({"revenue_amount": 5, "revenue_change_pct": 9, "capacity_change_pct": 40}, "growing", "capacity", "It sells already. Its capacity changed by +40 %. The limit is +10 %."),
    ({"revenue_change_pct": 25}, "unknown", "nothing", cl.NOTHING),  # it grows, and does not sell
    ({"revenue_pct": 12, "capex_pct": 30}, "investing", "capex", "30 % of its CapEx goes into the business, but only 12 % of its revenue comes from it."),
    ({"revenue_pct": 30, "capex_pct": 30}, "market", "revenue", f"30 % of its revenue comes from it. {SELLS}"),
    ({"stage_commercial": True, "capacity_planned": 3}, "investing", "capacity", "It plans new capacity: 3."),
    ({"revenue_pct": 4, "revenue_amount": 5, "milestone": "pilot"}, "market", "revenue", f"4 % of its revenue comes from it. {SELLS}"),
    ({"revenue_pct": 0, "revenue_amount": 5, "stage_commercial": True}, "market", "revenue", f"It states revenue from it. {SELLS}"),
    ({"stage_commercial": True, "milestone": "series_production", "stage_ideation": True}, "market", "stage", f"The report shows ongoing sales. {SELLS}"),
    ({"milestone": "first_commercial"}, "market", "milestone", f"Milestone: first commercial. {SELLS}"),
    ({"milestone": "series_production"}, "market", "milestone", f"Milestone: series production. {SELLS}"),
    ({"milestone": "lab", "stage_ideation": True}, "early", "milestone", f"Milestone: lab. {NO_SALES}"),
    ({"milestone": "demonstration"}, "early", "milestone", f"Milestone: demonstration. {NO_SALES}"),
    ({"stage_ideation": True, "stage_innovation": True}, "early", "stage", f"The report shows research on it. {NO_SALES}"),
    ({"stage_innovation": True, "rd_programme": "H2"}, "early", "stage", f"The report shows a pilot of it. {NO_SALES}"),
    ({"rd_programme": "H2"}, "early", "programme", f"It names an R&D programme. {NO_SALES}"),
    ({"backlog": 5}, "unknown", "nothing", cl.NO_KEYS),
]


@pytest.mark.parametrize(("stated", "kind", "decided_by", "reason"), RULES)
def test_the_table_of_the_rules(stated, kind, decided_by, reason):
    company = cl.classify(synthetic([("X", "m", key, value) for key, value in stated.items()]), [rating("X", "m")], {}, cl.Limits()).companies[0]
    assert (company.kind, company.decided_by, company.reason) == (kind, decided_by, reason)


def test_of_two_equal_activities_the_one_of_the_rating_counts_and_the_share_of_the_company_reading_is_only_for_it():
    both = synthetic([("X", "a", "milestone", "pilot"), ("X", "m", "milestone", "lab")])
    own = rating("X", "m").model_copy(update={"share_low": 55.0})
    assert cl.classify(both, [rating("X", "m")], {"X": {"a", "m"}}, cl.Limits()).companies[0].activity == "M"
    assert [(c.kind, c.activity) for c in cl.classify(both, [own], {"X": {"a", "m"}}, cl.Limits()).companies] == [("pure_play", "M")]
    assert cl.classify(both, [own], {"X": {"a", "m"}}, cl.Limits(pure_play=60, growing=10)).companies[0].kind == "market"
    stated = synthetic([("X", "a", "milestone", "pilot"), ("X", "m", "revenue_pct", 4)])
    assert cl.classify(stated, [own], {"X": {"a", "m"}}, cl.Limits()).companies[0].kind == "market"


def synthetic(rows: list[tuple[str, str, str, object]]) -> ThemeValuesView:
    fields = {key: ThemeValueField(field_id=f"t_{act}_{key}", key=key, name=key, activity_id=act, activity=act.upper(), type="number", unit=None)
              for _, act, key, _ in rows for act in (act,)}
    all_fields = [ThemeValueField(field_id=f"t_{act}_{key}", key=key, name=key, activity_id=act, activity=act.upper(), type="number", unit=None) for _, act, key, _ in rows]
    del fields
    made = [ThemeValueRow(company_id=c, name=c, field_id=f"t_{act}_{key}", status="clear", value=v, text=str(v), unit=None, period=None, quote=None, title=None, page=None,
                          url=None, confidence=0.9, reasons=[], approved_by="Ana") for c, act, key, v in rows]
    return ThemeValuesView(state="finished", reason=None, done=1, total=1, cost_usd=0, cost_limit_usd=None, missing=0, schema_version=1, fields=all_fields, rows=made)


def rating(company: str, activity: str, links: list[str] | None = None) -> CompanyRating:
    source = RatingSource(quote="q", title="t")
    return CompanyRating(
        company_id=company, name=company, run_id="r", rated_at="2026-01-01T00:00:00+00:00", activity_id=activity, activity=activity.upper(), rating="High", confidence=0.9, rationale="",
        source=source, links=[RatingLink(type=t, activity=activity.upper(), source=source) for t in links] if links is not None else None)


def test_a_company_gets_the_best_kind_of_its_activities_and_the_role_of_its_first_proven_link():  # AC-48, AC-50
    shown = synthetic([("X", "m", "milestone", "pilot"), ("X", "p", "revenue_pct", 4), ("X", "p", "revenue_change_pct", 20)])
    out = cl.classify(shown, [rating("X", "m", ["supplies", "makes"])], {"X": {"m", "p"}}, cl.Limits())
    company = out.companies[0]
    assert (company.kind, company.activity, company.decided_by) == ("growing", "P", "revenue") and company.role == "Makes it"
    assert cl.role_of(rating("Y", "m", [])) == cl.NOT_NAMED == cl.role_of(rating("Y", "m"))
    schemaless = synthetic([("X", "m", "process", "x")])
    assert cl.classify(schemaless, [rating("X", "m")], {}, cl.Limits()).companies[0].reason == cl.NO_KEYS


def test_the_type_of_a_corrected_value_follows_the_field():
    number = FieldDefinition(field_id="f", name="f", description="d", data_type=FieldDataType.PERCENTAGE, extraction_instructions="x")
    assert values_decisions.typed(number, "12.5") == 12.5
    with pytest.raises(Exception, match="has to be a number"):
        values_decisions.typed(number, True)
    yes = number.model_copy(update={"data_type": FieldDataType.BOOLEAN})
    assert values_decisions.typed(yes, "No") is False
    text = number.model_copy(update={"data_type": FieldDataType.STRING})
    limited = number.model_copy(update={"check_config": CheckConfig(min_value=0, max_value=100)})
    assert (values_decisions.typed(limited, 0), values_decisions.typed(limited, 100)) == (0, 100)
    for wrong, sentence in ((-1, "at least 0"), (100.5, "at most 100")):
        with pytest.raises(Exception, match=sentence):
            values_decisions.typed(limited, wrong)
    with pytest.raises(Exception, match="up to 2,000 characters"):
        values_decisions.typed(text, "x" * 2001)
