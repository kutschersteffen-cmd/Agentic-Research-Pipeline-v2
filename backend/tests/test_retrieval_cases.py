from __future__ import annotations

import hashlib
import http.server
import json
import re
import threading
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from arp.cli import app
from arp.golden_set import retrieval

FILLER = "Our revenue grew strongly this year and the dividend was raised. " * 2000  # far more than 12 chunks


def _write_case(tmp_path, company_id, field_id, gold, body):
    folder = tmp_path / "documents" / company_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.txt").write_text(body)
    return {"case_id": f"{company_id}-{field_id}", "schema_id": "transition_plan_indicators", "field_id": field_id,
            "company_id": company_id, "document": "report.txt", "gold": [{"span_text": gold}],
            "labelled_by": "agent", "spot_checked": False}


def _run(*args):
    return CliRunner().invoke(app, ["golden-set", "retrieval", *args])


@pytest.fixture(autouse=True)
def _postgres(pg, monkeypatch, tmp_path):  # the arp CLI needs its system of record
    monkeypatch.setenv("ARP_DOCUMENT_STORE_DIR", str(tmp_path / "store"))


def test_cases_mode_reports_recall_stale_spans_and_min_recall(tmp_path):
    cases = [
        _write_case(tmp_path, "a", "tp_a_ambition_3", "We commit to a net zero target for the whole group by 2045.",
                    FILLER + "We commit to a net zero target for the whole group by 2045. " + FILLER),
        # line breaks, an en dash and curly quotes in the document; plain text in the gold span
        _write_case(tmp_path, "b", "tp_a_emissions_59", 'Scope 1 GHG emissions were 1,234 tCO2e in 2023-2024 ("direct").',
                    FILLER + "Scope 1 GHG emissions were\n1,234 tCO2e in 2023–2024 (“direct”). " + FILLER),
        _write_case(tmp_path, "c", "tp_a_structure_15", "This sentence is not in the document.", FILLER),
    ]
    cases_file = tmp_path / "cases.json"
    cases_file.write_text(json.dumps(cases))
    out = tmp_path / "report.json"

    result = _run("--cases", str(cases_file), "--no-hybrid", "--no-rerank", "--out", str(out))
    assert result.exit_code == 0, result.output
    assert result.stdout.startswith("2 gold span(s) over 2 field(s): recall@5 100.0%, recall@12 100.0%")
    assert "Left out 1 span(s) whose text no longer matches the current parse." in result.stderr
    report = json.loads(out.read_text())
    assert report["run_id"] is None and report["stale_spans"] == 1 and report["misses"] == []

    result = _run("--cases", str(cases_file), "--no-hybrid", "--no-rerank", "--min-recall", "1.01")
    assert result.exit_code == 2  # out of range

    cases[2] = _write_case(tmp_path, "c", "tp_a_structure_15", "Totally unrelated words about lunch menus.",
                           FILLER + "Totally unrelated words about lunch menus.")  # no keyword: never in the top 12
    cases_file.write_text(json.dumps(cases))
    result = _run("--cases", str(cases_file), "--no-hybrid", "--no-rerank", "--min-recall", "0.9")
    assert result.exit_code == 1
    assert "recall@12 66.7% is below the minimum 90.0%" in result.stderr


@pytest.mark.parametrize("args", [[], ["--cases", "x.json", "--run-id", "r"]])
def test_exactly_one_source(args):
    result = _run(*args)
    assert result.exit_code == 2
    assert "Pass exactly one of --cases or --run-id." in result.stderr


def test_documents_are_downloaded_and_hash_checked(tmp_path):
    served = tmp_path / "served"
    served.mkdir()
    body = (FILLER + "We commit to a net zero target for the whole group by 2045. " + FILLER).encode()
    (served / "report.txt").write_bytes(body)
    handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(served), **k)  # noqa: E731
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        cases_file = tmp_path / "cases.json"
        cases_file.write_text(json.dumps([{
            "case_id": "a", "schema_id": "transition_plan_indicators", "field_id": "tp_a_ambition_3", "company_id": "a",
            "document": "report.txt", "gold": [{"span_text": "net zero target for the whole group by 2045"}],
            "labelled_by": "agent", "spot_checked": False}]))
        url = f"http://127.0.0.1:{server.server_port}/report.txt"
        documents = tmp_path / "documents.json"

        documents.write_text(json.dumps([{"company_id": "a", "document": "report.txt", "url": url + ".gone", "sha256": "0" * 64}]))
        result = _run("--cases", str(cases_file), "--no-hybrid", "--no-rerank")
        assert result.exit_code == 1  # a 404 is a clear error, not a traceback
        assert "Could not download report.txt" in result.stderr
        assert not list((tmp_path / "documents" / "a").glob("*"))  # no .part file left behind

        documents.write_text(json.dumps([{"company_id": "a", "document": "report.txt", "url": url, "sha256": "0" * 64}]))
        result = _run("--cases", str(cases_file), "--no-hybrid", "--no-rerank")
        assert result.exit_code == 1
        assert "Document report.txt does not match its recorded hash." in result.stderr
        assert not (tmp_path / "documents" / "a" / "report.txt").exists()

        sha = hashlib.sha256(body).hexdigest()
        documents.write_text(json.dumps([{"company_id": "a", "document": "report.txt", "url": url, "sha256": sha}]))
        result = _run("--cases", str(cases_file), "--no-hybrid", "--no-rerank")
        assert result.exit_code == 0, result.output
        assert (tmp_path / "documents" / "a" / "report.txt").read_bytes() == body

        (tmp_path / "documents" / "a" / "report.txt").write_bytes(body + b"tampered")
        result = _run("--cases", str(cases_file), "--no-hybrid", "--no-rerank")
        assert result.exit_code == 1  # a file already present is checked too
    finally:
        server.shutdown()


def test_tree_context_builds_trees_and_reports_unsummarised_nodes(tmp_path, monkeypatch):
    folder = tmp_path / "standins"
    (folder / "model").mkdir(parents=True)
    monkeypatch.setenv("ARP_STANDINS_DIR", str(folder))
    monkeypatch.delenv("ARP_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ARP_GEMINI_API_KEY", raising=False)
    body = "# A\n" + FILLER[:3000] + "\n# B\nWe commit to a net zero target for the whole group by 2045.\n# C\nend\n"
    cases_file = tmp_path / "cases.json"
    cases_file.write_text(json.dumps([_write_case(tmp_path, "a", "tp_a_ambition_3", "We commit to a net zero target", body)]))
    nodes = [{"node_id": i, "summary": "s", "key_terms": ["k"]} for i in ("0000", "0001")]  # no answer for C
    (folder / "model" / "TreeSummaries.json").write_text(json.dumps({"output": {"nodes": nodes}}))

    def calls():
        path = folder / "calls.jsonl"
        return [line for line in path.read_text().splitlines() if '"TreeSummaries"' in line] if path.exists() else []

    out = tmp_path / "off.json"
    off = _run("--cases", str(cases_file), "--no-hybrid", "--no-rerank", "--out", str(out))
    assert off.exit_code == 0, off.output
    assert "Tree context:" not in off.stderr and calls() == []
    report = json.loads(out.read_text())  # off: same keys as before tree context
    assert "tree_nodes" not in report and "tree_context_enabled" not in report["settings"]
    on = _run("--cases", str(cases_file), "--no-hybrid", "--no-rerank", "--tree-context")
    assert on.exit_code == 0, on.output
    assert "Tree context: 1 of 3 nodes have no summary." in on.stderr and calls()


# --- --timings-out (spec evidence-speed, slice 3) ---

GOLD = "We commit to a net zero target for the whole group by 2045."


def _cases_file(tmp_path, n=1):
    cases = [_write_case(tmp_path, f"c{i}", "tp_a_ambition_3", GOLD, FILLER + GOLD) for i in range(n)]
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(cases))
    return path


def _fake_evidence(monkeypatch, millis):
    """field_evidence returns nothing and advances the module's clock by the next of `millis` (one per call)."""
    clock, calls = [0.0], iter(millis)
    monkeypatch.setattr("arp.golden_set.retrieval.time", SimpleNamespace(perf_counter=lambda: clock[0]))

    def evidence(*args, **kwargs):
        clock[0] += next(calls) / 1000
        return []

    monkeypatch.setattr("arp.golden_set.retrieval.field_evidence", evidence)


def test_timings_file_has_the_report_keys_and_changes_nothing_else(tmp_path, monkeypatch):
    cases = _cases_file(tmp_path)
    calls = []
    real = retrieval.field_evidence
    monkeypatch.setattr(retrieval, "field_evidence", lambda *a, **k: calls.append(1) or real(*a, **k))
    base = ("--cases", str(cases), "--no-hybrid", "--no-rerank")

    plain = _run(*base, "--out", str(tmp_path / "report.json"))
    assert len(calls) == 1 and not (tmp_path / "x").exists()
    calls.clear()
    timed = _run(*base, "--timings-out", str(tmp_path / "x" / "evidence.json"))

    assert len(calls) == 2 and timed.exit_code == plain.exit_code == 0  # the second pass is the only extra call
    assert re.sub(r"; [\d.]+s median, [\d.]+s max", "", timed.stdout) == re.sub(r"; [\d.]+s median, [\d.]+s max", "", plain.stdout)
    timings = json.loads((tmp_path / "x" / "evidence.json").read_text())
    assert list(timings) == ["profile", "fields", "pass1_median_ms", "pass2_median_ms", "pass2_p90_ms",
                             "budget_pass2_median_ms", "within_budget"]
    assert timings["profile"] == "lean" and timings["fields"] == 1 and timings["budget_pass2_median_ms"] == 150
    assert timings["within_budget"] == (timings["pass2_median_ms"] <= 150)


def test_timings_are_medians_of_whole_milliseconds(tmp_path, monkeypatch):
    # 10 fields: pass 1 takes 5 ms each, pass 2 takes 10, 20, ... 100 ms
    _fake_evidence(monkeypatch, [5] * 10 + [10 * i for i in range(1, 11)])
    out = tmp_path / "evidence.json"
    result = _run("--cases", str(_cases_file(tmp_path, 10)), "--timings-out", str(out))
    assert result.exit_code == 0, result.output
    timings = json.loads(out.read_text())
    assert (timings["pass1_median_ms"], timings["pass2_median_ms"], timings["pass2_p90_ms"]) == (5, 55, 90)


def test_over_budget_is_reported_not_failed(tmp_path, monkeypatch):
    _fake_evidence(monkeypatch, [200, 200])
    out = tmp_path / "evidence.json"
    result = _run("--cases", str(_cases_file(tmp_path)), "--timings-out", str(out))
    assert result.exit_code == 0, result.output
    assert json.loads(out.read_text())["within_budget"] is False


def test_other_profiles_have_no_budget(tmp_path, monkeypatch):
    _fake_evidence(monkeypatch, [200, 200])
    monkeypatch.setenv("ARP_EVIDENCE_PROFILE", "fulltext")
    out = tmp_path / "evidence.json"
    assert _run("--cases", str(_cases_file(tmp_path)), "--timings-out", str(out)).exit_code == 0
    timings = json.loads(out.read_text())
    assert timings["profile"] == "fulltext" and timings["budget_pass2_median_ms"] is None and timings["within_budget"] is None


def test_timings_take_one_combination(tmp_path):
    out = tmp_path / "evidence.json"
    result = _run("--cases", str(_cases_file(tmp_path)), "--embed-model", "minilm,e5-large", "--timings-out", str(out))
    assert result.exit_code == 2
    assert "--timings-out takes one combination" in result.stderr and not out.exists()
