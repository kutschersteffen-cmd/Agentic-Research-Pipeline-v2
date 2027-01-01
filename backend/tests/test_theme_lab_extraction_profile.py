"""Spec theme-lab-extraction-profile, slice 1: the profile of a theme and how the values are read with it. Real Postgres; a stand-in reader."""

from __future__ import annotations

import pytest

from arp.api.auth import Principal
from arp.argus.profiles import ProfileStore, standard_settings
from arp.config import get_settings
from arp.domains.rd_lab.theme_builder import extraction_profile, values, values_view
from arp.job_runtime.job_manager import JobManager
from arp.schemas.common import JobStatus
from tests import test_theme_lab_values_slice1 as base
from tests.test_theme_builder_api import ANA, at

six, env, reader = base.six, base.env, base.reader  # the fixtures of the values tests


def profile(lab) -> dict:
    return lab.call("GET", f"{at(lab.state)}/extraction-profile")


def put(lab, name: str = "Standard", status: int = 200, **overrides) -> dict:
    return lab.call("PUT", f"{at(lab.state)}/extraction-profile", {"profile": name, "overrides": overrides}, status)


def quick(lab, **settings) -> None:
    ProfileStore(lab.dsn).create("Quick", standard_settings().model_copy(update={"mode": "cheap", **settings}))


def test_a_theme_with_no_choice_reads_with_the_default_profile(six):  # AC-1
    shown = profile(six)
    assert (shown["profile"], shown["label"], shown["overrides"], shown["missing_profile"], shown["problem"], shown["last_run"]) == ("Standard", "Standard", {}, None, None, None)
    assert shown["settings"]["batch_size"] == 8 and shown["app"]["model"]  # a profile that reads one value per call reads eight in a theme
    assert shown["base"] == shown["settings"]  # the page counts a difference from this, not from the profile of Argus


def test_a_choice_counts_for_every_user_and_does_not_change_the_profile(six):  # AC-2
    quick(six)
    put(six, "Quick", send_below_score=0.9)
    six.user = Principal(user_id="vic", name="Vic", role="analyst")
    shown = profile(six)
    assert (shown["label"], shown["settings"]["send_below_score"], shown["settings"]["mode"]) == ("Quick (changed)", 0.9, "cheap")
    assert shown["base"]["send_below_score"] == standard_settings().send_below_score
    assert ProfileStore(six.dsn).get("Quick").settings.send_below_score == standard_settings().send_below_score
    six.user = ANA


def test_a_batch_size_of_zero_is_a_difference_and_reads_each_value_in_its_own_call(six):  # AC-5
    shown = put(six, batch_size=0)
    assert (shown["settings"]["batch_size"], shown["label"]) == (0, "Standard (changed)")
    chosen = extraction_profile.choose(six.dsn, six.state["taxonomy_id"])
    assert chosen.run_settings(get_settings()).extraction_group_size == 0
    assert put(six, batch_size=8)["label"] == "Standard"  # eight is what Theme Lab counts anyway


@pytest.mark.usefixtures("reads_passages")
@pytest.mark.parametrize(("batch", "calls"), [(None, [4, 4]), (12, [3, 3])])
def test_the_batch_size_of_the_profile_sets_the_reading_calls_of_a_company(six, batch, calls):  # AC-4
    fields = [base.number(f"item{i}") for i in range(29)]
    model = base.Model({f"item{i}": (i + 1, f"The item{i} of Alpha AG was {i + 1} in FY2025.") for i in range(29)})
    if batch:
        put(six, batch_size=batch)
    used = extraction_profile.choose(six.dsn, six.state["taxonomy_id"]).run_settings(get_settings())
    base.read(fields, model, settings=used)
    assert model.calls["GroupDraft"] == calls[0]


def test_the_profile_is_chosen_for_the_reading_and_a_changed_profile_changes_no_row(six, reader):  # AC-7, AC-10, AC-12
    base.rated(six)
    reader.table["revenue_pct"] = {"value": 62, "confidence": 0.85}
    run_id = (base.start(six), base.values_run(six))[1]
    stored = six.runs.load_manifest(run_id).params
    assert (stored["settings_profile"], stored["settings"]["confidence_review_threshold"]) == ("Standard", 0.6)
    base.execute(six, run_id)
    shown = base.view(six)
    assert shown["profiles"] == ["Standard"] and shown["profile_changed"] is False
    assert shown["read_at"].startswith("20")  # when the newest value was read
    row = next(r for r in shown["rows"] if r["field_id"].endswith("_revenue_pct") and r["status"] != "not_stated")
    assert row["status"] == "clear"
    put(six, send_below_score=0.9)
    again = base.view(six)
    assert again["profile_changed"] is True and [(r["field_id"], r["status"]) for r in again["rows"]] == [(r["field_id"], r["status"]) for r in shown["rows"]]
    assert profile(six)["last_run"] == "Standard"


def test_every_value_is_read_again_on_request_and_a_stopped_reading_leaves_the_old_rows(six, reader):  # AC-8, AC-13
    base.reported(six, base.theme_run(six), "doc-")
    base.execute(six, (base.start(six), base.values_run(six))[1])
    quick(six)
    put(six, "Quick")
    assert base.view(six)["missing"] == 0 and base.start(six, 409)["detail"] == values.NOTHING_MISSING
    reader.asked.clear()
    run_id = (base.start(six, again=True), base.values_run(six))[1]
    assert six.runs.load_manifest(run_id).params["settings_profile"] == "Quick"
    manifest = six.runs.load_manifest(run_id)
    assert set(manifest.params["wanted"]) == set("ABCDEF") and manifest.params["again"] == {c: [] for c in "ABCDEF"}
    six.call("POST", f"{at(six.state)}/values/stop")
    JobManager(six.runs).finish_run(run_id)  # stopped before any company was read
    assert base.view(six)["old_rows"] == 6
    six.call("POST", f"{at(six.state)}/values/continue")
    base.execute(six, run_id)
    assert sorted(c for c, _ in reader.asked) == list("ABCDEF") and base.view(six)["old_rows"] == 0


def test_reading_everything_again_stops_at_the_limit_of_the_profile_unless_one_is_named(six, reader):
    base.reported(six, base.theme_run(six), "doc-")
    base.execute(six, (base.start(six), base.values_run(six))[1])
    assert base.view(six)["cost_limit_usd"] is None  # only the missing values, started without a limit
    put(six, "Standard", cost_limit_usd=7)
    base.start(six, again=True)
    assert base.view(six)["cost_limit_usd"] == 7
    base.execute(six, base.values_run(six))
    base.start(six, again=True, cost_limit_usd=3)
    assert base.view(six)["cost_limit_usd"] == 3


def test_a_profile_that_was_deleted_or_no_longer_fits_gives_the_default_with_the_reason(six):  # AC-9, AC-14
    quick(six)
    put(six, "Quick")
    ProfileStore(six.dsn)._repo.delete("Quick")  # noqa: SLF001
    gone = profile(six)
    assert (gone["profile"], gone["missing_profile"], gone["label"]) == ("Standard", "Quick", "Standard")
    put(six, "Standard", model="gemini-4-neon")  # the verifier of normal quality is gemini-helium: fine
    clash = ProfileStore(six.dsn)
    clash.create("Quick", standard_settings().model_copy(update={"mode": "max"}))
    put(six, "Quick")
    six.user = ANA
    stored = extraction_profile.ChoiceStore(six.dsn)
    stored.put(six.state["taxonomy_id"], extraction_profile.ProfileChoice(profile="Quick", overrides={"model": "gemini-4-neon", "reading": "passages"}))
    broken = profile(six)
    assert broken["problem"] and broken["profile"] == "Standard" and broken["label"] == "Standard"


def test_a_choice_that_does_not_fit_is_not_stored(six):  # AC-15, AC-16
    before = profile(six)
    assert put(six, "Nobody", 404)["detail"] == 'There is no profile "Nobody".'
    assert "reranker" in put(six, "Standard", 422, search="words", reranker="cross-encoder")["detail"]
    assert profile(six) == before
    six.user = Principal(user_id="vi", name="Vi", role="viewer")
    put(six, "Standard", 403)
    assert profile(six) == before


def test_the_cost_limit_of_a_reading_after_a_theme_run_is_what_is_left_at_most_the_limit_of_the_profile(six, monkeypatch):  # AC-11
    run = JobManager(six.runs).create_run("theme", {"cost_limit_usd": 5.0, "schema_values": True, "taxonomy_id": six.state["taxonomy_id"]}, 1)
    run = run.model_copy(update={"estimated_cost_usd": 3.0, "status": JobStatus.COMPLETED})
    six.runs.save_manifest(run)
    seen = {}
    monkeypatch.setattr(values.ThemeValues, "start", lambda self, plan, schema, **kw: seen.update(kw) or "run")
    monkeypatch.setattr(values.ThemeValues, "plan", lambda self, schema, stored, **kw: values.Plan({"A": ["f"]}, {}, []))
    monkeypatch.setattr(values.ThemeValues, "schema", lambda self: object())
    ProfileStore(six.dsn).create("Small", standard_settings().model_copy(update={"cost_limit_usd": 1}))
    put(six, "Small")
    assert values.read_after_theme_run(get_settings(), six.runs, run.run_id) == "run" and seen["cost_limit_usd"] == 1
    put(six, "Standard")
    assert values.read_after_theme_run(get_settings(), six.runs, run.run_id) == "run" and seen["cost_limit_usd"] == 2.0


def test_a_row_is_judged_by_the_reading_it_comes_from():  # AC-10
    row = base.stored(confidence=0.85, send_below=0.7)
    assert values_view.status_of(row, 0.9) == ("clear", [])
    assert values_view.status_of(row.model_copy(update={"send_below": 0.9}), 0.6)[0] == "doubtful"
    assert values_view.status_of(row.model_copy(update={"send_below": None}), 0.6) == ("clear", [])


def test_the_pdf_reader_of_the_profile_counts_for_the_reading_only(six):  # AC-6
    put(six, parser="text")
    chosen = extraction_profile.choose(six.dsn, six.state["taxonomy_id"])
    assert chosen.run_settings(get_settings()).pdf_parser == "text" and get_settings().pdf_parser != "text"
    assert chosen.run_params(get_settings())["settings"]["pdf_parser"] == "text"
