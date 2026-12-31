"""Spec theme-lab-values, slice 2: deciding the values, the clear values, the Classification and what a submitted list keeps.
Real Postgres; the extraction is a stand-in that answers from a table by company and key."""

# ruff: noqa: F811  (the fixture `six` is imported and used as an argument)
from __future__ import annotations

import csv
import io
from types import SimpleNamespace

import pytest

from arp.api.auth import Principal, authorize
from arp.api.main import app
from arp.domains.rd_lab.theme_builder import classification as cl
from arp.domains.rd_lab.theme_builder import values, values_decisions
from arp.domains.rd_lab.theme_builder.ratings import CompanyRating, RatingLink, RatingSource
from arp.domains.rd_lab.theme_builder.values_view import ThemeValueField, ThemeValueRow, ThemeValuesView
from arp.platform.llm.base import LLMUsage
from arp.schemas.common import Citation, DocType
from arp.schemas.datapoints import ExtractedField, FieldDataType, FieldDefinition, ValueState
from tests.test_theme_builder_api import ANA, BEN, at, env  # noqa: F401  (the fixture)
from tests.test_theme_lab_run_settings import SIX, rate_all, six  # noqa: F401  (the fixture)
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
    assert decide(read, "A", "backlog", decision="correct", value=1200000)["value"] == 1200000.0
    assert decide(read, "C", "backlog", status=422, decision="approve")["detail"] == "There is no value to decide."
    assert decide(read, "A", "capacity", status=422, decision="correct")["detail"] == "A corrected value needs a value."


def test_a_rejected_value_counts_as_not_stated_and_a_value_read_again_is_open_again(read):
    rejected = decide(read, "A", "revenue_pct", decision="reject")
    assert (rejected["status"], rejected["value"], rejected["decision"]["state"]) == ("not_stated", None, "rejected")
    assert kinds(read)["A"][0] != "pure_play"
    doc = values_decisions.ValueStore(read.dsn).get(f"{read.state['taxonomy_id']}:v{read.state['version']}")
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
    decide(read, "A", "capacity", decision="approve")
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
    assert lines[0] == ["Company", "Activity", "Value", "Result", "Unit", "Period", "Status", "Decided by", "Note", "Quote", "Source", "Page"]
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
    decide(read, "C", "capex_pct", decision="reject")
    assert kinds(read)["C"] == ("early", "milestone")
    decide(read, "A", "revenue_pct", decision=None)
    read.call("PUT", f"{at(read.state)}/classification/limits", {"pure_play": 70, "growing": 30})
    assert (kinds(read)["A"], kinds(read)["B"]) == (("investing", "capacity"), ("market", "revenue"))
    read.user = BEN
    assert read.call("GET", f"{at(read.state)}/classification")["limits"] == {"pure_play": 70.0, "growing": 30.0}
    read.call("PUT", f"{at(read.state)}/classification/limits", {"pure_play": 0, "growing": 30}, 422)
    assert read.call("GET", f"{at(read.state)}/classification")["limits"]["pure_play"] == 70.0


def test_a_company_is_final_when_it_and_its_values_and_its_clear_results_are_decided(read):  # AC-51
    shown = read.call("GET", f"{at(read.state)}/classification")
    assert shown["preliminary"] == 6 and not any(c["final"] for c in shown["companies"])
    decide(read, "A", "capacity", decision="approve")
    clear_values = [[i["company_id"], i["field_id"]] for g in read.call("GET", f"{at(read.state)}/clear") for i in g.get("items", []) if i["company_id"] == "A"]
    read.call("PUT", f"{at(read.state)}/clear", {"company_ids": ["A"], "values": clear_values, "approved": True})
    final = {c["company_id"]: c["final"] for c in read.call("GET", f"{at(read.state)}/classification")["companies"]}
    assert final["A"] is True and final["B"] is False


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
    text = SimpleNamespace(value=500, text="500 MW planned", unit=None)
    assert cl.verdict_of(cl.facts_of({"capacity": text}), cl.Limits()).decided_by == "capacity"  # type: ignore[dict-item]
    assert cl.verdict_of(cl.facts_of({cl.PLANNED_KEY: SimpleNamespace(value=3, text="3", unit=None)}), cl.Limits()).decided_by == "capacity"  # type: ignore[dict-item]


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
    with pytest.raises(Exception, match="up to 2,000 characters"):
        values_decisions.typed(text, "x" * 2001)
