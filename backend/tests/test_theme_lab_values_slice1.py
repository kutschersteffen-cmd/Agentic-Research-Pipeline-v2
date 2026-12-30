"""Spec theme-lab-values, slice 1: the run that reads the values of a theme's schema, what it stores and what `GET …/values` shows.
Real Postgres; the extraction is a stand-in that answers from a table."""

# ruff: noqa: F811  (the fixture `six` is imported and used as an argument)
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from arp.config import get_settings
from arp.domains.rd_lab.theme_builder import values, values_view
from arp.domains.rd_lab.theme_builder.store import RunSettings
from arp.job_runtime.job_manager import COST_STOP, JobManager
from arp.job_runtime.jobs import cancel_queued
from arp.platform.llm.base import LLMUsage
from arp.schemas.common import Citation, DocType, SourceDocument
from arp.schemas.datapoints import ExtractedField, ValueState
from tests.test_theme_builder_api import at, env  # noqa: F401  (the fixture)
from tests.test_theme_lab_run_settings import SIX, choose, rate_all, six  # noqa: F401  (the fixture)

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

    async def read_values(company, schema, field_ids, **_):
        asked.append((company.company_id, list(field_ids)))
        rows = [answer(f, **table[f.rsplit("_", 2)[-2] + "_" + f.rsplit("_", 1)[-1] if f.endswith("_pct") else f.rsplit("_", 1)[-1]]) for f in field_ids if _key(f) in table]
        return rows, LLMUsage(), 0.01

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
    assert shown["fields"][0]["key"] == "revenue_pct" and len(shown["fields"]) == 22  # Recommended, and the graph's parts and materials
    row = next(r for r in shown["rows"] if r["company_id"] == "A" and r["field_id"].endswith("_revenue_pct"))
    assert (row["status"], row["value"], row["quote"], row["page"], row["reasons"]) == ("clear", 62, "We make electrolysers.", 3, [])
    capacity = next(r for r in shown["rows"] if r["company_id"] == "A" and r["field_id"].endswith("_capacity"))
    assert (capacity["status"], capacity["reasons"]) == ("doubtful", ["The quote was not found in the report."])
    assert next(r for r in shown["rows"] if r["company_id"] == "A" and r["field_id"].endswith("_backlog"))["status"] == "not_stated"
    assert start(six, 409)["detail"] == values.NOTHING_MISSING


def test_a_row_counts_for_the_same_report_and_field_version_only_and_an_error_is_read_again(six, reader):  # AC-8, AC-9, AC-11
    rated(six)
    execute(six, (start(six), values_run(six))[1])
    stored = values.Stored.of(six.runs, values.values_runs(six.runs, six.state["taxonomy_id"]))
    assert len(stored.rows) == 6 * 22 and stored.read == set("ABCDEF")
    definition = next(f for f in six.http.get(f"/api/theme-builder{at(six.state)}/schema").json()["fields"] if f["field_id"].endswith("_backlog"))
    field = SimpleNamespace(field_id=definition["field_id"], version=definition["version"])
    assert stored.has("A", field, "doc-A") and stored.has("A", field, None)
    assert not stored.has("A", field, "doc-newer")  # a newer report: read again
    assert not stored.has("A", SimpleNamespace(field_id=field.field_id, version=field.version + 1), "doc-A")  # a new version of the field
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


def test_the_schema_has_to_be_approved_and_the_cost_estimate_counts_the_calls_of_the_busiest_activity(six):  # AC-14, AC-31
    listed = choose(six)
    assert listed["value_calls_per_activity"] == 3 + 22  # three reading calls for 22 fields, and a check for each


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


# --- where the run does not show -------------------------------------------------------------------------------------------


def test_the_run_of_values_is_not_in_the_list_of_runs(six, reader):  # AC-25
    rated(six)
    reader.table["revenue_pct"] = {"value": 62}
    start(six)
    run_id = values_run(six)
    execute(six, run_id)
    assert run_id not in [m.run_id for m in six.runs.list_runs()]
    assert run_id in [m.run_id for m in six.runs.list_runs(values.RUN_TYPE)]
