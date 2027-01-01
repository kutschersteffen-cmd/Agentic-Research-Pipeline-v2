"""Spec theme-lab-values, slice 1: the run that reads the values of a theme's schema, what it stores and what `GET …/values` shows.
Real Postgres; the extraction is a stand-in that answers from a table."""

# ruff: noqa: F811  (the fixture `six` is imported and used as an argument)
from __future__ import annotations

import asyncio
import re
import threading
from collections import Counter
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from arp.argus.profiles import ProfileOverrides, ProfileStore, standard_settings
from arp.config import get_settings
from arp.db.engine import get_engine
from arp.domains.rd_lab.theme_builder import extraction_profile, values, values_view
from arp.domains.rd_lab.theme_builder.store import RunSettings
from arp.extraction.extractor_agent import ExtractionDraft, FieldDraft, GroupDraft, PeriodValue
from arp.extraction.steps import MODES
from arp.job_runtime.job_manager import COST_STOP, JobManager
from arp.job_runtime.jobs import cancel_queued
from arp.platform.llm.base import LLMUsage
from arp.runtime import job_kinds
from arp.schemas.common import Citation, CompanyRef, DocType, JobStatus, SourceDocument
from arp.schemas.datapoints import (
    DataPointSchema,
    ExtractedField,
    FieldDefinition,
    ValueState,
)
from arp.schemas.rules import RequiresRule
from tests.test_theme_builder_api import ANA, BEN, at, env  # noqa: F401  (the fixture)
from tests.test_theme_lab_run_settings import SIX, approve_theme_version, choose, rate_all, six  # noqa: F401  (the fixture)

pytestmark = pytest.mark.usefixtures("pg")


class Registry:
    def __init__(self) -> None:
        self.fetched: list[str] = []

    async def fetch_all(self, company):
        self.fetched.append(company.company_id)
        return [SourceDocument(doc_id=f"doc-{company.company_id}", company_id=company.company_id, doc_type=DocType.ANNUAL_REPORT_10K, title="Annual report 2025",
                               full_text="We make electrolysers.", published_at="2999-01-01")]

    def unread_error(self, company):
        return None


def answer(field_id: str, value, *, grounded: bool = True, confidence: float = 0.9, **extra) -> ExtractedField:
    cites = [Citation(doc_id="d", doc_type=DocType.ANNUAL_REPORT_10K, quote="We make electrolysers.", grounded=grounded, page=3)]
    return ExtractedField(field_id=field_id, field_name=field_id, value=value, raw_value_text=str(value), citations=cites if value is not None else [],
                          confidence=confidence, grounded=grounded, value_state=ValueState.FOUND if value is not None else ValueState.NOT_FOUND, **extra)


@pytest.fixture
def reader(monkeypatch):
    """The extraction: what it is asked, and the answers it gives (a table of field key -> row arguments)."""
    asked: list[tuple[str, list[str]]] = []
    table: dict[str, dict] = {}

    def _key(field_id: str) -> str:
        return next((k for k in table if field_id.endswith(f"_{k}")), "")

    async def fake(company, schema, field_ids, **kw):
        asked.append((company.company_id, list(field_ids)))
        return [answer(f, **table[_key(f)]) for f in field_ids if _key(f)], LLMUsage(), 0.01

    monkeypatch.setattr(values.argus, "read_values", fake)
    return SimpleNamespace(asked=asked, table=table)


def view(lab) -> dict:
    return lab.call("GET", f"{at(lab.state)}/values")


def start(lab, status: int = 201, **body) -> dict:
    return lab.call("POST", f"{at(lab.state)}/values/run", body, status)


def values_run(lab) -> str:
    return values.values_runs(lab.runs, lab.state["taxonomy_id"])[0].run_id


def field_ids(lab) -> list[str]:
    """The fields of the theme's one activity: Recommended, and the graph's parts and materials."""
    return [f["field_id"] for f in lab.call("GET", f"{at(lab.state)}/schema")["fields"]]


def execute(lab, run_id: str) -> None:
    """What the worker does with the queued job."""
    cancel_queued(lab.dsn, run_id)
    manifest = lab.runs.load_manifest(run_id)
    asyncio.run(values.execute_values_run(
        run_id, manifest, lab.runs.load_companies(run_id), settings=get_settings(), run_store=lab.runs, llm=None, verifier_llm=None, registry=Registry()))


def rated(six) -> None:
    rate_all(six)


# --- the switch --------------------------------------------------------------------------------------------------------------


def test_the_switch_is_off_in_a_scope_saved_before_and_a_run_keeps_what_it_was_started_with(six):  # AC-1
    assert RunSettings.model_validate({"passages": 12}).schema_values is False
    assert choose(six)["scope"]["schema_values"] is False
    assert choose(six, schema_values=True)["scope"]["schema_values"] is True
    assert view(six)["state"] == "not_started"
    assert choose(six, schema_values=False)["scope"]["schema_values"] is False
    assert view(six)["state"] == "off"


# --- who and what is read --------------------------------------------------------------------------------------------------


def test_the_values_of_the_activities_a_company_is_in_are_read_once_and_a_second_start_has_nothing_to_read(six, reader):  # AC-4, AC-7, AC-20
    rated(six)
    reader.table["revenue_pct"] = {"value": 62}
    reader.table["capacity"] = {"value": 500, "grounded": False}
    run_id = (start(six), values_run(six))[1]
    assert {c for c, _ in reader.asked} == set()  # the job has not run
    execute(six, run_id)
    assert sorted(c for c, _ in reader.asked) == list("ABCDEF")
    shown = view(six)
    assert (shown["state"], shown["missing"], shown["done"], shown["total"]) == ("finished", 0, 6, 6)
    assert shown["fields"][0]["key"] == "revenue_pct" and [f["field_id"] for f in shown["fields"]] == field_ids(six)
    row = next(r for r in shown["rows"] if r["company_id"] == "A" and r["field_id"].endswith("_revenue_pct"))
    assert (row["status"], row["value"], row["quote"], row["page"], row["reasons"]) == ("clear", 62, "We make electrolysers.", 3, [])
    capacity = next(r for r in shown["rows"] if r["company_id"] == "A" and r["field_id"].endswith("_capacity"))
    assert (capacity["status"], capacity["reasons"]) == ("doubtful", ["The quote was not found in the report."])
    assert next(r for r in shown["rows"] if r["company_id"] == "A" and r["field_id"].endswith("_backlog"))["status"] == "not_stated"
    assert start(six, 409)["detail"] == values.NOTHING_MISSING


def test_a_row_counts_for_the_same_report_and_question_only_and_an_error_is_read_again(six, reader):  # AC-8, AC-9, AC-11
    rated(six)
    execute(six, (start(six), values_run(six))[1])
    stored = values.Stored.of(six.runs, values.values_runs(six.runs, six.state["taxonomy_id"]))
    assert set(stored.rows) == {(c, f) for c in "ABCDEF" for f in field_ids(six)} and stored.read == set("ABCDEF")
    definition = next(f for f in six.http.get(f"/api/theme-builder{at(six.state)}/schema").json()["fields"] if f["field_id"].endswith("_backlog"))
    field = FieldDefinition.model_validate(definition)
    assert stored.has("A", field, "doc-A") and stored.has("A", field, None)
    assert not stored.has("A", field, "doc-newer")  # a newer report: read again
    assert not stored.has("A", field.model_copy(update={"extraction_instructions": "Look for something else."}), "doc-A")  # another question
    assert stored.has("A", field.model_copy(update={"version": field.version + 1, "check_config": field.check_config.model_copy(update={"max_value": 7})}), "doc-A")  # other limits only
    stored.rows[("A", field.field_id)].not_found_reason = "extraction_failed"
    assert not stored.has("A", field, "doc-A")


def test_a_run_of_values_blocks_a_new_run_and_the_submit_and_can_be_stopped_and_continued(six, reader):  # AC-12, AC-13
    rated(six)
    assert six.call("POST", f"{at(six.state)}/values/stop", None, 409)["detail"] == values.NOT_RUNNING
    run_id = (start(six), values_run(six))[1]
    assert view(six)["state"] == "running"
    assert start(six, 409)["detail"] == values.RUN_GOING
    assert six.call("POST", f"{at(six.state)}/run", {"company_ids": ["A"]}, 409)["detail"] == values.READING_VALUES
    assert six.call("POST", f"{at(six.state)}/ratings-submit", None, 409)["detail"] == values.READING_VALUES
    assert six.call("POST", f"{at(six.state)}/values/continue", None, 409)["detail"] == values.NOT_STOPPED
    stopped = six.call("POST", f"{at(six.state)}/values/stop")
    assert stopped["state"] in ("stopping", "stopped")
    JobManager(six.runs).finish_run(run_id)
    assert view(six)["state"] == "stopped"
    six.call("POST", f"{at(six.state)}/values/continue")
    assert view(six)["state"] == "running"


def test_the_reading_of_a_company_that_fails_leaves_the_others_and_is_the_only_one_read_next(six, reader, monkeypatch):  # AC-11
    rated(six)
    real = values.argus.read_values

    async def failing(company, *a, **kw):
        if company.company_id == "B":
            raise RuntimeError("The model did not answer.")
        return await real(company, *a, **kw)

    monkeypatch.setattr(values.argus, "read_values", failing)
    execute(six, (start(six), values_run(six))[1])
    shown = view(six)
    assert (shown["missing"], {r["company_id"] for r in shown["rows"]}) == (1, set("ACDEF"))
    monkeypatch.setattr(values.argus, "read_values", real)
    reader.asked.clear()
    execute(six, (start(six), values_run(six))[1])
    assert [c for c, _ in reader.asked] == ["B"] and view(six)["missing"] == 0


@pytest.mark.usefixtures("reads_passages")
def test_the_schema_has_to_be_approved_and_the_cost_estimate_counts_the_calls_of_the_busiest_activity(six):  # AC-14, AC-31
    listed = choose(six)
    fields = len(field_ids(six))
    assert fields > 16 and listed["value_calls_per_activity"] == -(-fields // 8) + fields  # one reading call for eight fields, and a check for each


# --- after a theme run -------------------------------------------------------------------------------------------------------


def theme_run(lab, **params) -> str:
    run_id = rate_all(lab)
    JobManager(lab.runs)._update(run_id, lambda m: m.params.update(params))  # noqa: SLF001
    return run_id


def test_a_finished_run_with_the_switch_on_starts_the_run_of_values_with_what_is_left_of_its_limit(six, reader):  # AC-3, AC-16
    run_id = theme_run(six, schema_values=True, cost_limit_usd=5.0)
    JobManager(six.runs)._update(run_id, lambda m: setattr(m, "estimated_cost_usd", 3.0))  # noqa: SLF001
    started = values.read_after_theme_run(get_settings(), six.runs, run_id)
    manifest = six.runs.load_manifest(started)
    assert (manifest.run_type, manifest.params["theme_run_id"], manifest.params["cost_limit_usd"], sorted(manifest.params["wanted"])) == (
        "theme_values", run_id, 2.0, list("ABCDEF"))
    assert values.read_after_theme_run(get_settings(), six.runs, run_id) is None  # a repeated job starts none


def test_a_theme_run_at_its_limit_starts_no_run_of_values_and_a_stopped_or_a_switched_off_one_neither(six):  # AC-2, AC-6, AC-15
    run_id = theme_run(six, schema_values=True, cost_limit_usd=5.0)
    JobManager(six.runs)._update(run_id, lambda m: setattr(m, "estimated_cost_usd", 5.0))  # noqa: SLF001
    assert values.read_after_theme_run(get_settings(), six.runs, run_id) is None
    shown = view(six)
    assert (shown["state"], shown["reason"], shown["missing"]) == ("not_started", "limit", 6)
    assert values.values_runs(six.runs, six.state["taxonomy_id"]) == []
    assert values.read_after_theme_run(get_settings(), six.runs, theme_run(six)) is None  # the switch is off


def test_a_run_that_stopped_for_its_cost_says_so(six, reader):
    rated(six)
    run_id = (start(six, cost_limit_usd=1.0), values_run(six))[1]
    JobManager(six.runs).stop_for_cost(run_id)
    JobManager(six.runs).finish_run(run_id)
    shown = view(six)
    assert (shown["state"], shown["reason"], shown["cost_limit_usd"]) == ("stopped", "cost", 1.0) and COST_STOP


# --- what an answer is -------------------------------------------------------------------------------------------------------


def stored(**kw) -> values.StoredValue:
    return values.StoredValue(field_id="f", field_version=1, activity_id=None, doc_id="d", read_at="2026-12-30T00:00:00Z", **{"value": 5, "grounded": True, "state": "found", "confidence": 0.9, **kw})


def test_an_answer_is_not_stated_failed_doubtful_or_clear():  # AC-20, AC-21, AC-29
    status = values_view.status_of
    assert status(stored(), 0.6) == ("clear", [])
    assert status(stored(value=None, state="not_found", review_reasons=["not_grounded"]), 0.6) == ("not_stated", [])
    assert status(stored(value=False), 0.6) == ("not_stated", [])  # a yes/no value answered "no"
    assert status(stored(value=None, state="not_found", not_found_reason="extraction_failed"), 0.6) == ("error", [])
    assert status(stored(grounded=False), 0.6) == ("doubtful", ["The quote was not found in the report."])
    assert status(stored(review_reasons=["verifier_disagrees", "auto_corrected", "adjudicator_unresolved"], conflicting=True), 0.6) == ("doubtful", [
        "The second model does not agree.", "ARP corrected the unit or the period.", "ARP marks this value for a check.", "The sources contradict each other."])
    assert status(stored(checks=[values.StoredCheck(check_id="rule.share_le_100", layer=2, severity="warn")], confidence=0.4), 0.6) == ("doubtful", ["A rule is broken: share_le_100.", "ARP is not sure."])
    reviewed = values.StoredCheck(check_id="critical_review", layer=5, severity="warn", detail="Another segment.")
    assert status(stored(checks=[reviewed]), 0.6) == ("doubtful", ["Another segment."])  # spec critical-review


# --- where the run does not show -------------------------------------------------------------------------------------------


def test_the_run_of_values_is_not_in_the_list_of_runs(six, reader):  # AC-25
    rated(six)
    reader.table["revenue_pct"] = {"value": 62}
    start(six)
    run_id = values_run(six)
    execute(six, run_id)
    assert run_id not in [m.run_id for m in six.runs.list_runs()]
    assert run_id in [m.run_id for m in six.runs.list_runs(values.RUN_TYPE)]


# --- starting, continuing and the newest report ------------------------------------------------------------------------------


def reported(lab, run_id: str, name: str) -> None:
    """The rating of every company of the run names this report, as the matching stores it."""
    with get_engine(lab.dsn).begin() as conn:
        conn.execute(text("UPDATE run_results SET result = jsonb_set(result, '{report}', jsonb_build_object('doc_id', :name || (result->>'company_id'), 'title', 'R', "
                          "'published_at', '2026-01-01')) WHERE run_id = :run"), {"run": run_id, "name": name})


def test_two_starts_at_once_make_one_run(six, reader):
    rated(six)
    answers: list[int] = []
    threads = [threading.Thread(target=lambda: answers.append(six.http.post(f"/api/theme-builder{at(six.state)}/values/run", json={}).status_code)) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(answers) == [201, 409, 409, 409] and len(values.values_runs(six.runs, six.state["taxonomy_id"])) == 1


def test_a_stopped_theme_run_that_is_continued_reads_the_values_when_it_is_finished(six, reader, monkeypatch):
    run_id = theme_run(six, schema_values=True)
    JobManager(six.runs)._update(run_id, lambda m: setattr(m, "status", JobStatus.CANCELLED))  # noqa: SLF001
    six.call("POST", f"{at(six.state)}/run/continue")
    with get_engine(six.dsn).connect() as conn:
        (kind,) = conn.execute(text("SELECT kind FROM jobs WHERE run_id = :r AND status = 'queued'"), {"r": run_id}).one()

    async def finished(_params):
        JobManager(six.runs).finish_run(run_id)

    monkeypatch.setattr(job_kinds, "_run_job", finished)
    monkeypatch.setattr(job_kinds, "_run_store", lambda _settings: six.runs)
    job_kinds.register_job_kinds()
    from arp.job_runtime.jobs import _KINDS

    for attempt in (1, 2):  # a repeated job starts none twice (AC-28)
        asyncio.run(_KINDS[kind].handler({"_run_id": run_id, "_attempt": attempt, "settings": {}}))
        assert [m.params["theme_run_id"] for m in values.values_runs(six.runs, six.state["taxonomy_id"])] == [run_id]
        JobManager(six.runs).finish_run(values_run(six), error="interrupted")  # also when the reading it started is over


def test_a_theme_run_is_not_continued_while_values_are_read(six, reader):
    run_id = theme_run(six)
    JobManager(six.runs)._update(run_id, lambda m: setattr(m, "status", JobStatus.CANCELLED))  # noqa: SLF001
    start(six)
    assert six.call("POST", f"{at(six.state)}/run/continue", None, 409)["detail"] == values.READING_VALUES


def test_values_read_from_a_newer_report_than_the_rating_names_are_not_read_again(six, reader):
    run_id = theme_run(six)
    reported(six, run_id, "older-")
    execute(six, (start(six), values_run(six))[1])  # the reading finds `doc-A`, which came out after the theme run
    assert view(six)["missing"] == 0 and start(six, 409)["detail"] == values.NOTHING_MISSING
    reported(six, theme_run(six), "newest-")  # the theme run read the companies again, from yet another report (AC-9)
    assert view(six)["missing"] == 6


def test_a_run_at_its_limit_says_so_also_after_an_earlier_reading_until_someone_starts_one(six, reader):
    rated(six)
    execute(six, (start(six), values_run(six))[1])
    run_id = theme_run(six, schema_values=True, cost_limit_usd=5.0)
    reported(six, run_id, "newest-")
    JobManager(six.runs)._update(run_id, lambda m: setattr(m, "estimated_cost_usd", 5.0))  # noqa: SLF001
    assert values.read_after_theme_run(get_settings(), six.runs, run_id) is None
    assert (view(six)["state"], view(six)["reason"], six.call("GET", f"{at(six.state)}/run")["values"]["state"]) == ("not_started", "limit", "not_started")
    start(six)
    assert (view(six)["state"], view(six)["reason"]) == ("running", None)


def test_a_person_can_start_the_reading_only_while_the_list_is_a_draft(six, reader, monkeypatch):  # AC-30
    rated(six)
    run_id = (start(six), values_run(six))[1]
    six.call("POST", f"{at(six.state)}/values/stop")
    JobManager(six.runs).finish_run(run_id)
    for state, said in (("in_review", "The ratings wait for approval. Finish that before you start a new run."), ("ratified", "The ratings are approved. A new run opens them again.")):
        monkeypatch.setattr("arp.api.routers.theme_values.ratings.workspace_of", lambda *_a, now=state: SimpleNamespace(lifecycle_state=now))
        assert six.call("POST", f"{at(six.state)}/values/continue", None, 409)["detail"] == said and start(six, 409)["detail"] == said


def test_the_models_of_the_reading_are_those_of_the_profile(six, reader):  # AC-17, AC-3 of theme-lab-extraction-profile
    rated(six)
    ProfileStore(six.dsn).create("Quick", standard_settings().model_copy(update={"mode": "cheap"}))
    six.call("PUT", f"{at(six.state)}/extraction-profile", {"profile": "Quick", "overrides": {}})
    start(six)
    manifest = six.runs.load_manifest(values_run(six))
    cheap = MODES["cheap"]
    assert (manifest.model, manifest.verifier_model) == (cheap.llm_model, cheap.llm_verifier_model) and cheap.llm_model != cheap.llm_verifier_model
    assert manifest.params["settings_profile"] == "Quick"


# --- the real extraction with a stand-in model -----------------------------------------------------------------------------------

ACME = CompanyRef(company_id="A", name="Alpha")


class Model:
    """Answers each field from `said` (field id -> number, sentence of the report) and agrees with every answer it checks."""

    def __init__(self, said: dict[str, tuple[float, str]]) -> None:
        self.said, self.calls = said, Counter()

    async def complete_structured(self, *, prompt: str, output_model, **_):
        self.calls[output_model.__name__] += 1
        if "agrees" in output_model.model_fields:
            return output_model(agrees=True, notes="", confidence=0.9), LLMUsage()
        if output_model is GroupDraft:
            return GroupDraft(fields=[FieldDraft(field_id=f, draft=self._draft(f, prompt)) for f in re.findall(r"field_id: (\S+)", prompt)]), LLMUsage()
        return self._draft(re.search(r"Field: (\S+)", prompt)[1].lower(), prompt), LLMUsage()

    def _draft(self, field_id: str, prompt: str) -> ExtractionDraft:
        if field_id not in self.said:
            return ExtractionDraft(values=[], confidence=0.9)
        value, quote = self.said[field_id]
        doc_id = re.findall(r"doc_id=(\S+)", prompt.partition(quote)[0])[-1]  # the report the sentence stands in
        return ExtractionDraft(values=[PeriodValue(value=value, raw_value_text=str(value), period_text="FY2025", citations=[Citation(doc_id=doc_id, doc_type=DocType.ANNUAL_REPORT_10K, quote=quote)])], confidence=0.9)


def number(field_id: str, **extra) -> FieldDefinition:
    return FieldDefinition(field_id=field_id, name=field_id.capitalize(), description=field_id, data_type="number", extraction_instructions=field_id, seed_keywords=[field_id], **extra)


def standard_run_settings():
    """The settings a run of values has under the profile Standard: the profile, not the code, says that eight values share a call."""
    base = extraction_profile.theme_base(standard_settings())
    return extraction_profile.Chosen("Standard", "Standard", base, ProfileOverrides()).run_settings(get_settings())


def read(fields: list[FieldDefinition], model: Model, wanted: list[str] | None = None, *, again=(), previous=None, documents=None, cut_off=None, settings=None):
    report = SourceDocument(doc_id="r", company_id="A", doc_type=DocType.ANNUAL_REPORT_10K, title="Report", published_at="2026-02-01",
                            full_text="Alpha AG annual report 2025.\n\n" + "\n\n".join(quote for _, quote in model.said.values()))

    async def fetch_all(_company):
        return documents or [report]

    async def go():
        return await values.read_company(
            ACME, DataPointSchema(name="S", fields=fields), wanted or [f.field_id for f in fields], set(again), previous or {}, lambda _f: None,
            registry=SimpleNamespace(fetch_all=fetch_all, unread_error=lambda _c: None), llm=model, verifier_llm=model, settings=settings or standard_run_settings(), cut_off=cut_off, limit=asyncio.Semaphore(4))

    return {v["field_id"]: values.StoredValue.model_validate(v) for v in asyncio.run(go()).row["values"]}


@pytest.mark.usefixtures("reads_passages")
def test_twenty_nine_values_take_four_reading_calls_and_a_check_each_and_are_read_word_for_word():  # AC-18
    fields = [number(f"item{i}") for i in range(29)]
    model = Model({f"item{i}": (i + 1, f"The item{i} of Alpha AG was {i + 1} in FY2025.") for i in range(29)})
    found = read(fields, model)
    assert dict(model.calls) == {"GroupDraft": 4, "VerifierOutput": 29}
    assert {f: (v.value, v.quote, v.title, v.doc_id) for f, v in found.items()} == {f"item{i}": (i + 1, f"The item{i} of Alpha AG was {i + 1} in FY2025.", "Report", "r") for i in range(29)}
    assert [values_view.status_of(v, 0.6) for v in found.values()] == [("clear", [])] * 29


def test_a_broken_rule_says_what_the_rule_says():  # AC-23
    fields = [number("sales", rules=[RequiresRule(rule_id="rule_7f3a", kind="requires", field="stage")]), number("stage")]
    found = read(fields, Model({"sales": (62, "The sales of Alpha AG were 62 in FY2025.")}))
    names = values_view.rule_names(DataPointSchema(name="S", fields=fields))
    assert values_view.status_of(found["sales"], 0.6, names) == ("doubtful", ["A rule is broken: Sales needs Stage."])


def test_a_field_read_again_keeps_its_row_when_nothing_changed():  # AC-26 (a run that was started before values hang together no more)
    fields = [number("sales"), number("orders", rules=[RequiresRule(rule_id="r", kind="requires", field="sales")]), number("staff")]
    model = Model({"sales": (62, "The sales of Alpha AG were 62 in FY2025."), "orders": (9, "The orders of Alpha AG were 9 in FY2025.")})
    before = read(fields, model)
    assert set(read(fields, model, ["sales", "orders"], again=["sales"], previous=before)) == {"orders"}
    assert set(read(fields, model, ["sales", "orders"], again=["sales"], previous={"sales": before["sales"].model_copy(update={"value": 50})})) == {"sales", "orders"}


def test_nothing_is_read_from_a_report_after_the_cut_off():  # AC-24
    def report(doc_id: str, day: str, sentence: str) -> SourceDocument:
        return SourceDocument(doc_id=doc_id, company_id="A", doc_type=DocType.ANNUAL_REPORT_10K, title=doc_id, published_at=day, full_text=f"Alpha AG annual report.\n\n{sentence}")

    both = [report("late", "2026-11-02", "The sales of Alpha AG were 99 in FY2025."), report("early", "2026-02-01", "Its sales are not given for any year.")]
    model = Model({"sales": (99, "The sales of Alpha AG were 99 in FY2025.")})
    assert (read([number("sales")], model, documents=both)["sales"].doc_id, read([number("sales")], model, documents=both)["sales"].grounded) == ("late", True)
    cut = read([number("sales")], model, documents=both, cut_off="2026-10-31")["sales"]
    assert (cut.doc_id, cut.grounded) == ("early", False)  # the late report is not among the documents, so its sentence is not found


def test_the_value_of_the_newest_period_is_kept():  # AC-22
    rows = [answer("f", 1, period_end="2024-12-31"), answer("f", 2, period_end="2025-12-31"), answer("f", 3)]
    assert values.newest_row(rows).value == 2 and values.newest_row(rows[2:]).value == 3 and values.newest_row([]) is None


def test_a_company_that_only_stored_data_names_is_not_read(six, reader, monkeypatch):  # AC-27
    rated(six)
    rows = values.ThemeValues.rated
    monkeypatch.setattr(values.ThemeValues, "rated", lambda self: [r.model_copy(update={"not_read": "known_only", "decision": "open"}) if r.company_id == "B" else r for r in rows(self)])
    start(six)
    assert sorted(six.runs.load_manifest(values_run(six)).params["wanted"]) == list("ACDEF")
    execute(six, values_run(six))
    assert view(six)["missing"] == 0


def test_a_new_version_of_the_theme_shows_the_rows_and_can_not_stop_the_run_of_the_old_one(six, reader):  # AC-10
    rated(six)
    execute(six, (start(six), values_run(six))[1])
    six.state = approve_theme_version(six, six.state)
    schema = six.call("GET", f"{at(six.state)}/schema-draft")["schema"]
    six.user = BEN
    assert six.http.post(f"/api/extraction/schemas/{schema['schema_id']}/versions/{schema['version']}/release", json={"expected": schema}).status_code == 200
    six.user = ANA
    assert six.state["version"] == 2
    rated(six)
    shown = view(six)
    assert (shown["state"], shown["missing"], len(shown["rows"])) == ("finished", 0, 6 * len(shown["fields"]))
    assert start(six, 409)["detail"] == values.NOTHING_MISSING
    JobManager(six.runs)._update(values_run(six), lambda m: setattr(m, "status", JobStatus.CANCELLED))  # noqa: SLF001
    assert view(six)["state"] == "off"  # a stopped run of the old version is continued on its own page


def test_a_new_rule_is_checked_with_the_stored_values_and_only_a_new_value_is_read(six, reader, monkeypatch):  # AC-23, AC-26; AC-21 of theme-lab-schema-rules
    reported(six, theme_run(six), "doc-")
    reader.table["backlog"] = {"value": 9}
    execute(six, (start(six), values_run(six))[1])
    released = values.ThemeValues.schema

    def with_rule(self):
        schema = released(self)
        amount = next(f.field_id for f in schema.fields if f.field_id.endswith("_revenue_amount"))
        rule = RequiresRule(rule_id="rule_7f3a", kind="requires", field=amount)
        added = number(next(f.field_id for f in schema.fields if f.field_id.endswith("_backlog")).removesuffix("backlog") + "extra", rules=[rule])
        return schema.model_copy(update={"fields": [*(f.model_copy(update={"version": 2, "rules": [rule]}) if f.field_id.endswith("_backlog") else f for f in schema.fields), added]})

    monkeypatch.setattr(values.ThemeValues, "schema", with_rule)
    row = next(r for r in view(six)["rows"] if r["company_id"] == "A" and r["field_id"].endswith("_backlog"))
    assert row["status"] == "doubtful" and row["reasons"][0].startswith("A rule is broken: ") and row["reasons"][0].endswith("revenue amount.") and "rule_7f3a" not in row["reasons"][0]
    start(six)
    params = six.runs.load_manifest(values_run(six)).params
    assert [f.rsplit("_", 1)[-1] for f in params["wanted"]["A"]] == ["extra"] and params["again"]["A"] == []  # the rule is checked with what was read


def test_a_report_that_could_not_be_read_is_an_error_and_no_report_is_an_empty_row():
    async def none(_company):
        return []

    def go(error):
        return asyncio.run(values.read_company(
            ACME, DataPointSchema(name="S", fields=[number("sales")]), ["sales"], set(), {}, lambda _f: None, registry=SimpleNamespace(fetch_all=none, unread_error=lambda _c: error),
            llm=None, verifier_llm=None, settings=get_settings(), cut_off=None, limit=asyncio.Semaphore(1)))

    assert go(None).row["values"] == []
    with pytest.raises(RuntimeError, match="no text"):
        go(RuntimeError("The PDF has no text."))


def test_a_value_keeps_the_address_of_the_uploaded_file():
    cited = Citation(doc_id="d", doc_type=DocType.ANNUAL_REPORT, quote="We make electrolysers.", company_id="ACME", source_filename="a b.pdf", page=3)
    doc = SourceDocument(doc_id="d", company_id="ACME", doc_type=DocType.ANNUAL_REPORT, title="Report", full_text="We make electrolysers.")
    row = answer("f", 5).model_copy(update={"citations": [cited]})
    stored = values.stored_value(row, number("f"), None, doc, {"d": "Report"})
    assert stored.url == f"/api/documents/ACME/{DocType.ANNUAL_REPORT.value}/a%20b.pdf/raw"
