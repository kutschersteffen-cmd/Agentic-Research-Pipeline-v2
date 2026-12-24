"""Company exposure per theme graph node (spec ontology-context, slice 1): the table, the sync from a finished theme run
(`arp db exposures sync` and the hook in `JobManager.finish_run`) and the ledger's Activities tab.

Real Postgres; a run is built straight in the run store, its graph straight in the graph tables."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from typer.testing import CliRunner

from arp.cli import app
from arp.core.auth import Principal
from arp.db import models as m
from arp.db.company_ledger import ledger
from arp.db.documents import DocumentRegistry
from arp.db.observations import record
from arp.db.postgres_models import CompanyThemeExposureModel as Exposure
from arp.db.postgres_models import ThemeGraphModel, ThemeGraphNodeModel
from arp.db.session import transaction
from arp.db.to_observations import to_observations
from arp.domains.data_hub.changes import merge_companies, undo_change
from arp.job_runtime.job_manager import JobManager
from arp.platform import hooks
from arp.research import theme_exposures
from arp.schemas.common import CompanyRef, RunManifest
from arp.schemas.thematic import ActivityDefinition, CompanyMatch, ThemeDefinition

NOW = datetime(2026, 12, 13, tzinfo=UTC)
ACTIVITIES = ("a1", "a2", "a3")
SYNC_ONE = "arp.research.theme_exposures.sync_run_exposures"


def add_graph(taxonomy_id="T", version=1, activities=("a1", "a2")) -> None:
    with transaction() as s:
        s.add(ThemeGraphModel(taxonomy_id=taxonomy_id, taxonomy_version=version, created_by="test"))
        s.flush()
        s.add_all(ThemeGraphNodeModel(
            taxonomy_id=taxonomy_id, taxonomy_version=version, node_id=f"n_{a}_v{version}", kind="BusinessActivity",
            name=f"Node {a}", activity_id=a, sources=[], status="approved", proposer={"kind": "user"}, proposed_at=NOW,
            methodology_version="v1") for a in activities)


def revenue(x, source, **extra):
    return {"revenue": {"value_pct": x, "source": source, **extra}, "capex": {"value_pct": None, "source": "unresolved"}}


def match(activity, verdict, estimate="significant", **keys) -> dict:
    d = CompanyMatch(company_id="alpha", name="Alpha", activity_id=activity, activity_name=f"Node {activity}", verdict=verdict,
                     exposure_estimate=estimate, confidence=0.9, adjudicator_rationale="r").model_dump(mode="json")
    return d | keys


def make_run(store, run_id="R", matches=None, *, params=None, status="completed", key="alpha", companies=("alpha",),
             run_type="theme") -> None:
    """A theme run with the given company matches on the result row `key`."""
    params = {"taxonomy_id": "T", "taxonomy_version": 1} if params is None else params
    store.save_manifest(RunManifest(run_id=run_id, run_type=run_type, status=status, params=params))
    store.save_companies(run_id, [CompanyRef(company_id=c, name=c.title()) for c in companies])
    if matches is not None:
        store.append_result(run_id, {"_key": key, "company_matches": matches})
    acts = [ActivityDefinition(activity_id=a, name=a, tier="core", in_scope_description="i", out_of_scope_description="o")
            for a in ACTIVITIES]
    store.put_input(run_id, "theme", ThemeDefinition(name="T", description="d", activities=acts).model_dump(mode="json"))


def basic_matches() -> list[dict]:
    return [match("a1", "include", revenue_exposure=revenue(0.34, "reported")), match("a2", "exclude", "none")]


@pytest.fixture
def store(run_store, monkeypatch):
    monkeypatch.setattr("arp.cli._shared._run_store", lambda: run_store)
    return run_store


def sync(*args):
    return CliRunner().invoke(app, ["db", "exposures", "sync", *args])


def stored(run_id="R") -> list[Exposure]:
    with transaction() as s:
        rows = s.scalars(select(Exposure).where(Exposure.run_id == run_id).order_by(Exposure.activity_id)).all()
        s.expunge_all()
        return list(rows)


LINE = "run R: {} exposures written, {} skipped (no node), {} skipped (company not in ledger), {} skipped (share out of range)"


# --- table ---------------------------------------------------------------------------------------------------------


def test_table_refuses_shares_out_of_range_and_unknown_verdicts(store):  # AC-2
    add_graph()
    make_run(store, matches=[])
    base = dict(run_id="R", taxonomy_id="T", taxonomy_version=1, node_id="n_a1_v1", activity_id="a1", verdict="include",
                exposure_estimate="minor")
    with transaction() as s:
        base["company_id"] = s.scalar(select(m.RunCompany.company_id))
    for bad in ({"share": 1.2}, {"share_low": 0.5, "share_high": 0.2}, {"verdict": "maybe"}):
        with pytest.raises(IntegrityError), transaction() as s:
            s.add(Exposure(**base | bad))
    assert stored() == []


# --- sync command --------------------------------------------------------------------------------------------------


def test_sync_stores_every_verdict_with_values_of_the_exposure_rules(store):  # AC-3, AC-3b
    add_graph()
    make_run(store, matches=basic_matches())
    result = sync("--run", "R")
    assert (result.exit_code, result.stdout.strip()) == (0, LINE.format(2, 0, 0, 0))
    a1, a2 = stored()
    assert (a1.verdict, float(a1.share), a1.basis, a1.role, a1.exposure_estimate) == ("include", 0.34, "reported", "maker", "significant")
    assert (a2.verdict, a2.share, a2.basis, a2.role) == ("exclude", None, None, None)


def test_sync_twice_leaves_the_same_rows(store):  # AC-8
    add_graph()
    make_run(store, matches=basic_matches())
    first = sync("--run", "R").stdout
    assert sync("--run", "R").stdout == first
    assert len(stored()) == 2


def test_sync_after_a_merge_keeps_the_moved_rows_so_it_can_be_undone(store):
    add_graph()
    make_run(store, matches=basic_matches())
    sync("--run", "R")
    ana = Principal(user_id="ana", name="Ana", role="analyst")
    with transaction() as s:
        alpha = s.scalar(select(m.RunCompany.company_id))
        kept = m.Company(name="Alpha Holding")
        s.add(kept)
        s.flush()
        merge = merge_companies(s, kept.id, alpha, ana).change_id
        kept_id = kept.id
    before = [(e.id, e.company_id) for e in stored()]
    assert {company for _, company in before} == {kept_id}
    sync("--run", "R")
    assert [(e.id, e.company_id) for e in stored()] == before
    with transaction() as s:
        undo_change(s, merge, ana)
    assert {e.company_id for e in stored()} == {alpha}


def test_sync_writes_only_the_row_that_changed(store):
    add_graph()
    make_run(store, matches=basic_matches())
    sync("--run", "R")
    a1, a2 = stored()
    with transaction() as s:
        s.get(Exposure, a1.id).verdict = "uncertain"
    sync("--run", "R")
    new_a1, new_a2 = stored()
    assert (new_a1.verdict, new_a1.id != a1.id, new_a2.id) == ("include", True, a2.id)


def test_sync_counts_matches_without_a_node_or_company(store):  # AC-4
    add_graph()
    make_run(store, matches=[*basic_matches(), match("a3", "include")])
    assert sync("--run", "R").stdout.strip() == LINE.format(2, 1, 0, 0)
    assert [r.activity_id for r in stored()] == ["a1", "a2"]


def test_sync_counts_a_result_row_with_no_run_company(store):  # AC-5
    add_graph()
    make_run(store, matches=basic_matches())
    store.append_result("R", {"_key": "stranger", "company_matches": [match("a1", "include")]})
    assert sync("--run", "R").stdout.strip() == LINE.format(2, 0, 1, 0)


def test_sync_keeps_a_modelled_range_and_label_basis(store):  # AC-6, AC-7
    add_graph()
    make_run(store, matches=[match("a1", "include", revenue_exposure=revenue(0.3, "modelled", low_pct=0.2, high_pct=0.45)),
                             match("a2", "include")])
    sync("--run", "R")
    a1, a2 = stored()
    assert (float(a1.share), float(a1.share_low), float(a1.share_high), a1.basis) == (0.3, 0.2, 0.45, "modelled")
    assert (a2.share, a2.basis) == (None, "label")


def test_sync_does_not_clamp_a_share_out_of_range(store):  # AC-5b
    add_graph()
    make_run(store, matches=[match("a1", "include", revenue_exposure=revenue(0.8, "modelled", low_pct=0.6, high_pct=1.2)),
                             match("a2", "exclude")])
    with transaction() as s:
        counts = theme_exposures.sync_run_exposures(s, store, "R")
    assert (counts.written, counts.invalid) == (1, 1)
    assert counts.line("R") == LINE.format(1, 0, 0, 1)
    assert [r.activity_id for r in stored()] == ["a2"]


@pytest.mark.parametrize(("setup", "code", "message"), [
    ({"status": "running"}, 1, "run R is running; only finished runs are synced"),
    ({"run_type": "extraction"}, 1, "unknown theme run 'R'"),
    ({"params": {"taxonomy_id": "T", "taxonomy_version": 1, "trial": True}}, 0, "run R is a trial; nothing written"),
    ({"params": {"taxonomy_id": "T", "taxonomy_version": 1, "outputs": ["excel"]}}, 0, "run R is a trial; nothing written"),
    ({"params": {}}, 0, "run R has no taxonomy; nothing written"),
    ({"params": {"taxonomy_id": "T"}}, 0, "run R has no taxonomy; nothing written"),
    ({"params": {"taxonomy_id": "T2", "taxonomy_version": 1}}, 1, "no theme graph for T2 v1"),
])
def test_sync_refuses_or_skips_a_run_it_cannot_write(store, setup, code, message):  # AC-9, AC-10, AC-11, AC-12, AC-12b, AC-13
    add_graph()
    make_run(store, matches=basic_matches(), **setup)
    result = sync("--run", "R")
    assert (result.exit_code, (result.stderr if code else result.stdout).strip()) == (code, message)
    assert stored() == []


def test_sync_of_an_unknown_run_is_refused(store):  # AC-10
    result = sync("--run", "X")
    assert (result.exit_code, result.stderr.strip()) == (1, "unknown theme run 'X'")


def test_sync_all_goes_oldest_first_and_reports_skips(store):  # AC-14
    add_graph()
    make_run(store, "R", basic_matches())
    make_run(store, "R4", basic_matches(), params={})
    with transaction() as s:
        s.execute(text("update runs set created_at = now() - interval '1 hour' where run_id = 'R'"))
    result = sync("--all")
    assert result.exit_code == 0
    assert result.stdout.splitlines() == [LINE.format(2, 0, 0, 0), "run R4 has no taxonomy; nothing written",
                                          "synced 1 runs, 2 exposures; skipped 1 runs"]


def test_sync_all_rolls_back_a_run_that_raises(store, monkeypatch):  # AC-14b
    add_graph()
    make_run(store, matches=basic_matches())
    real = theme_exposures.sync_run_exposures

    def write_then_fail(session, run_store, run_id):
        real(session, run_store, run_id)
        raise RuntimeError("boom")

    monkeypatch.setattr("arp.domains.rd_lab.public.sync_run_exposures", write_then_fail)
    result = sync("--all")
    assert result.exit_code == 0
    assert result.stdout.splitlines() == ["run R: not synced: boom", "synced 0 runs, 0 exposures; skipped 1 runs"]
    assert stored() == []


def test_sync_needs_exactly_one_of_run_and_all(store):  # AC-15, AC-15b
    for args in ((), ("--run", "R", "--all")):
        result = sync(*args)
        assert (result.exit_code, "give --run or --all" in result.stderr) == (2, True)


def test_sync_leaves_the_observations_alone(store):  # AC-42
    add_graph()
    make_run(store, matches=basic_matches())
    with transaction() as s:
        before = s.scalar(select(func.count()).select_from(m.FieldObservation))
    sync("--run", "R")
    with transaction() as s:
        assert s.scalar(select(func.count()).select_from(m.FieldObservation)) == before


# --- the hook in finish_run ----------------------------------------------------------------------------------------


@pytest.fixture
def finishing(store, monkeypatch):
    """A theme run still running, and the manager that finishes it, with the sync hook registered as `wire()` does."""
    monkeypatch.setattr(hooks, "_exposure_sync", theme_exposures.sync_after_finish)
    make_run(store, matches=basic_matches(), status="running")
    return JobManager(store)


def test_finishing_a_theme_run_stores_its_exposures(finishing):  # AC-16
    finishing.finish_run("R")
    assert len(stored()) == 0  # no graph yet: skipped without a word
    add_graph()
    finishing.finish_run("R")
    assert len(stored()) == 2


def test_a_run_that_finished_before_the_graph_is_synced_when_it_starts(finishing, store):
    finishing.finish_run("R")
    assert stored() == []
    add_graph()
    assert theme_exposures.sync_after_graph_init(store, "T", 1) == 1
    assert len(stored()) == 2


def test_graph_start_leaves_other_taxonomies_and_trials_alone(finishing, store):
    make_run(store, "R2", basic_matches(), params={"taxonomy_id": "OTHER", "taxonomy_version": 1})
    finishing.finish_run("R")
    add_graph()
    assert theme_exposures.sync_after_graph_init(store, "T", 1) == 1
    assert stored("R2") == []


def test_starting_the_graph_over_the_api_syncs_the_runs_that_finished_first(finishing, store, tmp_path, pg):
    from fastapi.testclient import TestClient

    from arp.api import deps
    from arp.api.auth import Principal, current_user
    from arp.api.main import app
    from arp.schemas.taxonomy import DerivationMethod
    from arp.storage.taxonomy_store import TaxonomyStore

    taxonomies = TaxonomyStore(pg)
    acts = [ActivityDefinition(activity_id=a, name=a, tier="core", in_scope_description="i", out_of_scope_description="o")
            for a in ("a1", "a2")]
    tid = taxonomies.create("T", ThemeDefinition(name="T", description="d", activities=acts), DerivationMethod.MANUAL).taxonomy_id
    make_run(store, "R", basic_matches(), params={"taxonomy_id": tid, "taxonomy_version": 1}, status="running")
    finishing.finish_run("R")
    assert stored() == []
    app.dependency_overrides.update({deps.get_taxonomy_store: lambda: taxonomies, deps.get_run_store: lambda: store,
                                     current_user: lambda: Principal(user_id="u", name="U", role="approver")})
    try:
        assert TestClient(app).post(f"/api/theme-graph/{tid}/1/init").status_code == 201
    finally:
        app.dependency_overrides.clear()
    assert len(stored()) == 2


def test_one_failing_run_does_not_stop_the_graph_sync(finishing, store, monkeypatch, caplog):
    finishing.finish_run("R")
    add_graph()
    monkeypatch.setattr(theme_exposures, "sync_run_exposures", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    assert theme_exposures.sync_after_graph_init(store, "T", 1) == 0
    assert "exposures not synced: boom" in caplog.text


def test_finishing_without_a_graph_is_silent(finishing, store, caplog):  # AC-16b
    manifest = finishing.finish_run("R")
    assert manifest.status.value == "completed"
    assert "exposures not synced" not in caplog.text


def test_a_failing_sync_is_only_logged(finishing, store, monkeypatch, caplog):  # AC-17
    add_graph()
    monkeypatch.setattr(SYNC_ONE, lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    manifest = finishing.finish_run("R")
    assert manifest.status.value == "completed"
    assert "exposures not synced: boom" in caplog.text


def test_other_run_types_and_failed_runs_are_not_synced(store, monkeypatch):
    calls = []
    monkeypatch.setattr(hooks, "_exposure_sync", lambda *a: calls.append(a))
    make_run(store, "E", [], run_type="extraction", status="running")
    make_run(store, "F", [], status="running")
    JobManager(store).finish_run("E")
    JobManager(store).finish_run("F", error="broke")
    assert calls == []


# --- the ledger ----------------------------------------------------------------------------------------------------


def company_of(run_id="R"):
    with transaction() as s:
        return s.scalar(select(m.RunCompany.company_id).where(m.RunCompany.run_id == run_id))


def exposures(company) -> list[dict]:
    with transaction() as s:
        out = ledger(s, company, "activities", today=NOW.date()).content
    return [e.model_dump() for e in out.exposures]


def test_ledger_lists_include_and_uncertain_with_evidence(store, pg):  # AC-19
    add_graph()
    cites = [{"doc_id": "d1", "doc_type": "10-K", "content_key": "ck", "page": 1, "quote": "q1"}, {"doc_id": "d1", "doc_type": "10-K", "content_key": "ck", "page": 2, "quote": "q2"}]
    matches = [match("a1", "include", revenue_exposure=revenue(0.34, "reported"), citations=cites), match("a2", "exclude", "none")]
    make_run(store, matches=matches)
    sync("--run", "R")
    company = company_of()
    DocumentRegistry(pg).register_document(doc_id="d1", company_id="alpha", doc_type="10-K", content_key="ck", title="AR",
                                           local_path=None, source_url=None)
    with transaction() as s:
        record(s, to_observations("theme", company, "R", {"company_matches": matches}, trial=False))
    [row] = exposures(company)
    assert (row["node_id"], row["node_name"], row["share"], row["basis"], row["run_id"], row["evidence_count"]) == (
        "n_a1_v1", "Node a1", 0.34, "reported", "R", 2)


def test_ledger_shows_the_newest_finished_run_of_a_taxonomy(store):  # AC-20, AC-20b
    add_graph()
    add_graph(version=2)
    make_run(store, "R", basic_matches())
    make_run(store, "R6", [match("a1", "uncertain")], params={"taxonomy_id": "T", "taxonomy_version": 2})
    sync("--run", "R")
    sync("--run", "R6")
    company = company_of()
    with transaction() as s:
        s.execute(text("update runs set created_at = now() - interval '1 hour' where run_id = 'R'"))
    [row] = exposures(company)
    assert (row["run_id"], row["verdict"], row["taxonomy_version"]) == ("R6", "uncertain", 2)
    with transaction() as s:
        s.execute(text("update runs set status = 'running' where run_id = 'R6'"))
    assert [e["run_id"] for e in exposures(company)] == ["R"]


def test_ledger_passes_over_a_run_that_is_running_again(store):  # AC-20b
    add_graph()
    make_run(store, "R", basic_matches())
    sync("--run", "R")
    with transaction() as s:
        s.execute(text("update runs set status = 'running' where run_id = 'R'"))
    assert exposures(company_of()) == []


def test_ledger_leaves_out_a_rejected_node(store):  # the ledger and ontology_context read the same rows
    add_graph()
    make_run(store, matches=[match("a1", "include"), match("a2", "include")])
    sync("--run", "R")
    assert len(exposures(company_of())) == 2
    with transaction() as s:
        s.execute(text("update theme_graph_nodes set status = 'rejected' where node_id = 'n_a1_v1'"))
    assert [e["node_id"] for e in exposures(company_of())] == ["n_a2_v1"]


def test_ledger_orders_by_share_with_nulls_last(store):  # AC-21
    add_graph(activities=("a1", "a2", "a3"))
    make_run(store, matches=[match("a1", "include", revenue_exposure=revenue(0.1, "reported")), match("a2", "include"),
                             match("a3", "include", revenue_exposure=revenue(0.5, "reported"))])
    sync("--run", "R")
    assert [e["share"] for e in exposures(company_of())] == [0.5, 0.1, None]


def test_ledger_without_exposures_is_empty(store):  # AC-22
    make_run(store, matches=[])
    assert exposures(company_of()) == []


def test_old_rows_stay_stored_after_a_newer_run(store):
    add_graph()
    make_run(store, "R", basic_matches())
    sync("--run", "R")
    make_run(store, "R2", [match("a1", "uncertain")])
    sync("--run", "R2")
    assert (len(stored("R")), len(stored("R2"))) == (2, 1)


def test_ledger_hides_a_company_whose_newest_run_only_excluded(store):  # Decision 4
    add_graph()
    make_run(store, "R", basic_matches())
    make_run(store, "R2", [match("a1", "exclude", "none")])
    sync("--run", "R")
    sync("--run", "R2")
    assert exposures(company_of()) == []
