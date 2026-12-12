"""theme-catalog-adopt: `arp theme-catalog adopt` (rows AC-1 to AC-13, AC-15, AC-16 of the spec). Real Postgres, the
commands through typer's CliRunner."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from arp.cli.theme_catalog import theme_catalog_app
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.theme_catalog import NAMESPACE
from arp.domains.rd_lab.theme_graph import init_graph, read_graph
from arp.schemas.taxonomy import DerivationMethod, TaxonomyStatus
from arp.schemas.thematic import ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore


def activity(theme: str, n: int, **over) -> dict:
    return {
        "activity_id": f"act_{theme}_{n}", "name": f"{theme} activity {n}", "human_approved": True,
        "in_scope_description": "Design and manufacture of the systems this theme is about, sold to customers of the theme.",
        "out_of_scope_description": "Adjacent activities that do not count.",
        "seed_keywords": [f"{theme}-kw-{n}-a", f"{theme}-kw-{n}-b"],
        "source_citation": {"doc_id": "doc_1", "doc_type": "other", "quote": "The company makes the systems this theme is about."},
        **over,
    }


def definition(name: str, **over) -> dict:
    key = name.split()[0].lower()
    return {"name": name, "description": f"{name} description", "activities": [activity(key, 1), activity(key, 2)], "kpis": [], **over}


@pytest.fixture
def run(pg, tmp_path, monkeypatch):
    """`call(*args)` -> (exit code, stdout lines); the folder `d` holds 01_a.json (Alpha theme) and 02_b.json (Beta theme)."""
    store = TaxonomyStore(dsn=pg)
    monkeypatch.setattr("arp.cli.theme_catalog._taxonomy_store", lambda: store)
    runner = CliRunner()
    folder = tmp_path / "d"
    folder.mkdir()
    (folder / "01_a.json").write_text(json.dumps(definition("Alpha theme")))
    (folder / "02_b.json").write_text(json.dumps(definition("Beta theme")))

    def call(*args: str):
        result = runner.invoke(theme_catalog_app, list(args))
        call.err = result.stderr
        return result.exit_code, [line for line in result.stdout.splitlines() if line]

    call.folder, call.store = folder, store
    return call


def adopt(run, folder: Path | None = None):
    return run("adopt", str(folder or run.folder), "--by", "owner")


def write(run, name: str, data) -> None:
    (run.folder / name).write_text(data if isinstance(data, str) else json.dumps(data))


def listed(run) -> list[str]:
    return run("list")[1]


def tid_of(run, name: str) -> str:
    return next(t.taxonomy_id for t in run.store.list_all() if t.name == name)


def test_adopt_makes_ratified_tracked_themes_ac1_ac2_ac3(run):
    code, lines = adopt(run)
    assert code == 0
    assert re.fullmatch(r"adopted tc_\w+ -> tax_\w+ v1 \(2 activities, tracked\)", lines[0])
    assert re.fullmatch(r"adopted tc_\w+ -> tax_\w+ v1 \(2 activities, tracked\)", lines[1])
    assert lines[2] == "adopt: 2 adopted, 0 unchanged, 0 left draft, 0 skipped of 2 files"
    shown = listed(run)
    assert re.fullmatch(r"tc_\w+  drafted  Alpha theme  \(1 sources\)  -> tax_\w+ \[tracked\]", shown[0])
    assert shown[-1] == "2 candidates"
    alpha = run.store.get(tid_of(run, "Alpha theme"))
    assert (alpha.status, alpha.ratified_by, alpha.derivation_method.value, alpha.version) == (TaxonomyStatus.RATIFIED, "owner", "manual", 1)


def test_adopt_starts_the_theme_graph_ac5(run):
    adopt(run)
    alpha = run.store.get(tid_of(run, "Alpha theme"))
    graph = read_graph(alpha)
    assert sorted(n.kind for n in graph.nodes) == ["BusinessActivity", "BusinessActivity", "Theme"]
    assert {x.status for x in [*graph.nodes, *graph.edges]} == {"approved"}
    assert [e.relation for e in graph.edges] == ["INCLUDES_ACTIVITY"] * 2


def test_adopt_again_changes_nothing_ac6_ac6b(run, pg):
    adopt(run)
    versions = [JsonDocumentRepo(pg, NAMESPACE).get_with_version(cid)[1] for cid in JsonDocumentRepo(pg, NAMESPACE).list_keys()]
    code, lines = adopt(run)
    assert versions == [JsonDocumentRepo(pg, NAMESPACE).get_with_version(cid)[1] for cid in JsonDocumentRepo(pg, NAMESPACE).list_keys()]
    assert code == 0
    assert [re.sub(r"tc_\w+", "<cid>", re.sub(r"tax_\w+", "<tid>", x)) for x in lines] == [
        "unchanged <cid> -> <tid> v1 (tracked)", "unchanged <cid> -> <tid> v1 (tracked)",
        "adopt: 0 adopted, 2 unchanged, 0 left draft, 0 skipped of 2 files"]
    assert {t.version for t in run.store.list_all()} == {1}
    cid = listed(run)[0].split("  ")[0]
    run("untrack", cid)
    assert "[tracked]" not in listed(run)[0]
    adopt(run)
    assert "[tracked]" in listed(run)[0]


def test_a_changed_file_makes_a_new_ratified_version_ac7(run):
    adopt(run)
    cid = listed(run)[0].split("  ")[0]
    changed = definition("Alpha theme")
    changed["activities"][0]["seed_keywords"].append("one more")
    write(run, "01_a.json", changed)
    _, lines = adopt(run)
    assert re.fullmatch(rf"adopted {cid} -> tax_\w+ v2 \(2 activities, tracked\)", lines[0])
    assert lines[1].startswith("unchanged ")
    alpha = run.store.get(tid_of(run, "Alpha theme"))
    assert (alpha.version, alpha.status, alpha.derivation_method.value, alpha.based_on_version) == (2, TaxonomyStatus.RATIFIED, "manual", 1)


def test_a_catalog_candidate_of_the_same_name_is_reused_ac8(run, tmp_path):
    csv = tmp_path / "c.csv"
    csv.write_text("name,description,source,source_url,wikidata_id\nAlpha theme,,Some list,,\n", encoding="utf-8")
    run("import", str(csv))
    cid = listed(run)[0].split("  ")[0]
    _, lines = adopt(run)
    assert lines[0].startswith(f"adopted {cid} -> ")
    shown = listed(run)
    assert shown[-1] == "2 candidates" and "Alpha theme  (2 sources)" in shown[0]


def test_open_graph_proposals_leave_a_draft_and_the_run_exit_0_ac9_ac9b(run):
    unapproved = definition("Alpha theme")
    for a in unapproved["activities"]:
        a["human_approved"] = False
    taxonomy = run.store.create("Alpha theme", ThemeDefinition(**unapproved), DerivationMethod.MANUAL)
    init_graph(taxonomy, "t")
    run("import", "--from-taxonomies")
    first = adopt(run)
    assert first[0] == 0
    cid, tid = listed(run)[0].split("  ")[0], taxonomy.taxonomy_id
    assert first[1][0] == f"left draft {cid} -> {tid} v2: 4 graph proposals open"
    assert first[1][1].startswith("adopted ")
    assert run.store.get(tid).status == TaxonomyStatus.DRAFT
    assert "[tracked]" not in listed(run)[0]
    again = adopt(run)
    assert again[0] == 0 and again[1][0] == first[1][0]
    assert run.store.get(tid).version == 2


@pytest.mark.parametrize(("file", "mutate", "reason"), [
    ("02_b.json", lambda d: d["activities"][1].update(human_approved=False), "activity 'beta activity 2' is not approved"),
    ("02_b.json", lambda d: d["activities"][0].pop("activity_id"), "activity 'beta activity 1' has no activity_id"),
])
def test_a_definition_that_is_not_ready_is_skipped_and_the_rest_adopted_ac10_ac11b(run, file, mutate, reason):
    data = definition("Beta theme")
    mutate(data)
    write(run, file, data)
    code, lines = adopt(run)
    assert code == 1
    assert lines[1] == f"skipped {file}: {reason}"
    assert lines[-1] == "adopt: 1 adopted, 0 unchanged, 0 left draft, 1 skipped of 2 files"
    assert [t.name for t in run.store.list_all()] == ["Alpha theme"]
    assert all("Beta theme" not in line for line in listed(run))


@pytest.mark.parametrize(("body", "line"), [
    ("{}", "skipped 03_c.json: not a theme definition: name: Field required"),
    ("{", "skipped 03_c.json: not a theme definition: __root__: "),
])
def test_a_file_that_is_no_definition_is_skipped_ac11_ac11c(run, body, line):
    write(run, "03_c.json", body)
    code, lines = adopt(run)
    assert code == 1
    assert lines[2].startswith(line)
    assert lines[-1] == "adopt: 2 adopted, 0 unchanged, 0 left draft, 1 skipped of 3 files"


def test_no_definitions_is_an_error_ac12(run, tmp_path):
    empty = tmp_path / "e"
    empty.mkdir()
    for folder in (str(empty), str(tmp_path / "missing")):
        code, _ = run("adopt", folder, "--by", "owner")
        assert code == 1 and run.err.strip() == f"no theme definitions in {folder}"
    assert listed(run) == ["0 candidates"]


def test_adopt_needs_by_ac13(run):
    assert run("adopt", str(run.folder))[0] == 2
    assert listed(run) == ["0 candidates"]


def test_a_definition_without_activities_does_not_stop_the_run(run):
    write(run, "00_gamma.json", {"name": "Gamma theme", "description": "g"})
    code, lines = adopt(run)
    assert code == 0
    assert lines[-1] == "adopt: 3 adopted, 0 unchanged, 0 left draft, 0 skipped of 3 files"  # the file has no "activities" key
