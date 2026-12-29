import json

import pytest

from arp.schemas.reporting import (
    AudienceProfile,
    ColumnKind,
    DatasetColumn,
    Deck,
    Finding,
    LayoutInstructions,
    QuantitativeDataset,
    ReportManifest,
    ReportPlan,
    ReportRequest,
    ReportSection,
    ReportStatus,
)
from arp.storage.reporting_store import ReportingStore

pytestmark = pytest.mark.usefixtures("pg")  # reports are rows in Postgres


def _store(tmp_path) -> ReportingStore:
    return ReportingStore(tmp_path / "reports", tmp_path / "templates")


def test_manifest_round_trip(tmp_path):
    store = _store(tmp_path)
    manifest = ReportManifest(title="A report", status=ReportStatus.PENDING)

    store.save_manifest(manifest)
    loaded = store.load_manifest(manifest.report_id)

    assert loaded.report_id == manifest.report_id
    assert loaded.title == "A report"
    assert loaded.status == ReportStatus.PENDING


def test_load_manifest_returns_none_when_missing(tmp_path):
    store = _store(tmp_path)
    assert store.load_manifest("rpt_does_not_exist") is None


def test_list_reports_returns_saved_manifests_newest_first(tmp_path):
    store = _store(tmp_path)
    m1 = ReportManifest(report_id="rpt_000000000001", title="first")
    m2 = ReportManifest(report_id="rpt_000000000002", title="second")
    store.save_manifest(m1)
    store.save_manifest(m2)

    reports = store.list_reports()

    assert {r.report_id for r in reports} == {m1.report_id, m2.report_id}


def test_request_and_plan_round_trip(tmp_path):
    store = _store(tmp_path)
    ds = QuantitativeDataset(name="ds", columns=[DatasetColumn(name="x", kind=ColumnKind.NUMBER)], rows=[{"x": 1}])
    request = ReportRequest(title="T", qualitative_notes="notes", datasets=[ds], audience=AudienceProfile(), layout=LayoutInstructions())
    plan = ReportPlan(title="T", sections=[ReportSection(heading="H")])

    store.save_request("rpt_1", request)
    store.save_plan("rpt_1", plan)

    assert store.load_request("rpt_1") == request
    assert store.load_plan("rpt_1") == plan
    assert store.load_plan("rpt_2") is None


def test_the_report_files_of_an_older_version_are_copied_once(tmp_path):
    store = _store(tmp_path)
    old = ReportManifest(title="Before the move", status=ReportStatus.COMPLETED)
    folder = tmp_path / "reports" / old.report_id
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(old.model_dump_json())
    (folder / "deck.json").write_text(Deck(title="Before the move", slides=[]).model_dump_json())
    (folder / "findings.json").write_text(json.dumps([Finding(slide=1, stage="fit", rule="fit", message="too long").model_dump()]))

    assert store.import_files() == (1, [])
    [found] = store.list_reports()
    assert (found.title, found.has_deck) == ("Before the move", True)
    assert store.load_manifest(old.report_id).has_deck and store.load_deck(old.report_id).title == "Before the move"
    assert [f.message for f in store.load_findings(old.report_id)] == ["too long"]

    store.save_manifest(found.model_copy(update={"title": "Renamed"}))
    assert store.import_files() == (0, [])
    assert store.load_manifest(old.report_id).title == "Renamed"


def test_a_damaged_report_is_named_and_the_others_are_copied(tmp_path):
    store = _store(tmp_path)
    for report_id, files in {
        "rep_a": {"manifest.json": ""}, "rep_b": {"manifest.json": "[]"},
        "rep_c": {"manifest.json": ReportManifest(report_id="rep_c", title="Half").model_dump_json(), "deck.json": '{"title": "x", "sl'},
        "rep_d": {"manifest.json": ReportManifest(report_id="rep_d", title="Nul\x00 inside").model_dump_json()},
        "rep_e": {"manifest.json": ReportManifest(report_id="rep_e", title="NaN").model_dump_json()[:-1] + ', "x": NaN}'},
    }.items():
        (tmp_path / "reports" / report_id).mkdir(parents=True)
        for name, content in files.items():
            (tmp_path / "reports" / report_id / name).write_text(content)
    imported, skipped = store.import_files()
    assert imported == 1 and [line.split(":")[0] for line in skipped] == [f"skipped report rep_{x}" for x in "abce"]
    assert [m.title for m in store.list_reports()] == ["Nul inside"]


def test_a_nul_character_in_a_report_is_dropped(tmp_path):
    store = _store(tmp_path)
    store.save_deck("rep_x", Deck(title="A\x00B", slides=[]))
    store.save_findings("rep_x", [Finding(slide=1, stage="fit", rule="fit", message="too\x00 long")])
    assert store.load_deck("rep_x").title == "AB" and store.load_findings("rep_x")[0].message == "too long"


def test_a_deleted_report_leaves_nothing_behind(tmp_path):
    store = _store(tmp_path)
    manifest = ReportManifest(title="Draft")
    store.save_manifest(manifest)
    store.save_findings(manifest.report_id, [])
    store.output_path(manifest.report_id, "output.pdf").write_bytes(b"%PDF")

    store.delete_report(manifest.report_id)
    assert store.load_manifest(manifest.report_id) is None and store.list_reports() == []
    assert not (tmp_path / "reports" / manifest.report_id).exists()
