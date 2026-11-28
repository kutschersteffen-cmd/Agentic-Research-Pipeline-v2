"""Area 1 (Feature 1 / PR F1): Wave 0b Spec Amendments, 7-Draft Approval & v2 Constitution."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

from tests.e2e_roadmap.helpers import BACKEND_ROOT, REPO_ROOT, SPECS_DIR, load_arch_guard, read_spec_text

SEVEN_DRAFT_SPECS = [
    "2026-11-25-extraction-trace-parse-report.md",
    "2026-11-25-matcher-shared-retrieval.md",
    "2026-11-25-thematic-universe-quick-fixes.md",
    "2026-11-25-theme-precision-scorecard.md",
    "2026-11-25-theme-radar-screen.md",
    "2026-11-25-theme-radar-signal-store.md",
    "2026-11-26-theme-risk-mode.md",
]

ALL_13_ROADMAP_SPECS = [
    *SEVEN_DRAFT_SPECS,
    "2026-11-25-argus-screens.md",
    "2026-11-25-extraction-retrieval-bundle.md",
    "2026-11-25-research-desk-wave1.md",
    "2026-11-26-theme-company-exposure.md",
    "2026-11-26-theme-funnel-tuning.md",
    "2026-11-26-theme-revenue-share.md",
]


def _imported_modules(py_file: Path) -> set[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


# ---------------------------------------------------------------------------
# Tier 1 — Happy Path (5 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier1
def test_t1_gov_all_seven_draft_specs_approved():
    """All 7 Draft specs from Nov 25-26 must carry Approved status after F1."""
    for name in SEVEN_DRAFT_SPECS:
        header = "\n".join(read_spec_text(name).splitlines()[:25])
        assert not re.search(r"status:\s*draft", header, re.IGNORECASE), f"{name} is still Draft"
        assert re.search(r"status:\s*approved", header, re.IGNORECASE), f"{name} missing Approved status"


@pytest.mark.tier1
def test_t1_gov_track_a_specs_amended_for_v2_paths():
    """Track A specs reflect v2 canonical trace, xbrl_store, review_queue, HashRouter & 4/5-link ArgusTabs."""
    argus = read_spec_text("2026-11-25-argus-screens.md")
    desk = read_spec_text("2026-11-25-research-desk-wave1.md")
    trace = read_spec_text("2026-11-25-extraction-trace-parse-report.md")
    assert "arp/job_runtime/review_queue.py" in argus or "arp.job_runtime.review_queue" in argus
    assert "HashRouter" in argus
    assert "arp/storage/xbrl_store.py" in desk or "arp.storage.xbrl_store" in desk
    assert "arp/job_runtime/trace.py" in trace or "arp.job_runtime.trace" in trace


@pytest.mark.tier1
def test_t1_gov_track_b_specs_amended_for_v2_constitution():
    """Track B specs reflect core_sectors, arp.core.auth, arp/cli/risk_view.py, xbrl_store & resume.py."""
    exp = read_spec_text("2026-11-26-theme-company-exposure.md")
    risk = read_spec_text("2026-11-26-theme-risk-mode.md")
    rev = read_spec_text("2026-11-26-theme-revenue-share.md")
    matcher = read_spec_text("2026-11-25-matcher-shared-retrieval.md")
    assert "arp/core/auth.py" in exp or "arp.core.auth" in exp
    assert "arp/cli/risk_view.py" in risk or "arp.cli.risk_view" in risk
    assert "core_sectors" in risk
    assert "arp/storage/xbrl_store.py" in rev or "arp.storage.xbrl_store" in rev
    assert "arp/orchestration/resume.py" in rev or "arp.orchestration.resume" in rev
    assert "core_sectors" in matcher


@pytest.mark.tier1
def test_t1_gov_track_c_specs_amended_for_worker_and_clustering():
    """Track C specs reflect LightScanScheduler in arp/worker/main.py, IntervalScheduler, SignalStore & text_clustering."""
    sig = read_spec_text("2026-11-25-theme-radar-signal-store.md")
    radar = read_spec_text("2026-11-25-theme-radar-screen.md")
    assert "arp/worker/main.py" in sig or "arp.worker.main" in sig
    assert "IntervalScheduler" in sig
    assert "arp/emerging_themes/signal_store.py" in sig or "arp.emerging_themes.signal_store" in sig
    assert "arp/text_clustering.py" in radar or "arp.text_clustering" in radar


@pytest.mark.tier1
def test_t1_gov_arch_guard_zero_violations_and_empty_allowlist():
    """v2 modular-monolith constitution: 0 layer violations, 0 module SCCs, 0 package SCCs, empty allowlist."""
    arch_guard = load_arch_guard()
    result = arch_guard.analyze(BACKEND_ROOT / "arp")
    assert result.layer_violations == []
    assert result.module_cycle_edges == []
    assert result.package_cycle_edges == []
    allowlist = json.loads((REPO_ROOT / ".github" / "arch_allowlist.json").read_text(encoding="utf-8"))
    for bucket in allowlist.values():
        if isinstance(bucket, list):
            assert bucket == []


# ---------------------------------------------------------------------------
# Tier 2 — Boundary & Negative Checks (5 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier2
def test_t2_gov_no_stale_opensearch_or_retrieval_backend_in_specs():
    """Wave 0b amendments remove OpenSearch and retrieval_backend requirements from retrieval/matcher/trace specs."""
    for name in (
        "2026-11-25-extraction-retrieval-bundle.md",
        "2026-11-25-matcher-shared-retrieval.md",
        "2026-11-25-extraction-trace-parse-report.md",
    ):
        body = read_spec_text(name)
        assert 'retrieval_backend="bm25"' not in body, f"stale retrieval_backend in {name}"
        assert "opensearch_client=" not in body, f"stale opensearch_client= kwarg in {name}"
        lines = body.splitlines()
        for i, line in enumerate(lines):
            if "opensearch_client" in line or "retrieval_backend" in line:
                window = "\n".join(lines[max(0, i - 1) : i + 2]).lower()
                assert "removed" in window or "retired" in window, (
                    f"stale active OpenSearch/retrieval_backend reference in {name}: {line.strip()}"
                )


@pytest.mark.tier2
def test_t2_gov_argus_spec_retires_xbrl_tab_and_financials_tnfd_runs():
    """Amended argus-screens spec explicitly drops retired #/xbrl tab and financials/tnfd active presets."""
    body = read_spec_text("2026-11-25-argus-screens.md")
    assert "XBRL Facts" not in body or "removed" in body.lower() or "retired" in body.lower()
    assert "ARGUS_RUN_TYPES" in body or "4 links" in body.lower() or "four links" in body.lower()


@pytest.mark.tier2
def test_t2_gov_radar_spec_drops_removed_v1_screens():
    """Amended theme-radar-screen spec notes v2 removal of #/decision, #/index, #/strategyReplication, #/signals & retires AC-55."""
    body = read_spec_text("2026-11-25-theme-radar-screen.md")
    assert "arp/text_clustering.py" in body or "arp.text_clustering" in body
    assert re.search(r"AC-55.{0,80}(retired|removed|dropped|n/a)", body, re.IGNORECASE | re.DOTALL)


@pytest.mark.tier2
def test_t2_gov_core_nace_strict_leaf_and_no_argus_desk_cross_imports():
    """arp/core/nace.py imports stdlib/arp.core only, and arp.argus <-> arp.research_desk stay decoupled."""
    nace_file = BACKEND_ROOT / "arp" / "core" / "nace.py"
    assert nace_file.is_file()
    tree = ast.parse(nace_file.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("arp"):
            assert node.module.startswith("arp.core"), f"non-core import in arp/core/nace.py: {node.module}"
    for src_pkg, forbidden in (("argus", "arp.research_desk"), ("research_desk", "arp.argus")):
        pkg_dir = BACKEND_ROOT / "arp" / src_pkg
        if not pkg_dir.is_dir():
            continue
        for py in pkg_dir.rglob("*.py"):
            text = py.read_text(encoding="utf-8")
            assert forbidden not in text, f"Forbidden cross-package import {forbidden} in {py}"


@pytest.mark.tier2
def test_t2_gov_all_13_specs_present_and_scorecard_funnel_keep_runtime_in_research():
    """All 13 specs exist; scorecard & funnel specs use post-#343 core_sectors and keep runtime readers in arp/research/."""
    for name in ALL_13_ROADMAP_SPECS:
        assert (SPECS_DIR / name).is_file(), f"Missing spec: {name}"
    scorecard = read_spec_text("2026-11-25-theme-precision-scorecard.md")
    funnel = read_spec_text("2026-11-26-theme-funnel-tuning.md")
    assert "core_sectors" in scorecard
    assert "arp/research/" in scorecard
    assert "arp/research/" in funnel
    mods = _imported_modules(BACKEND_ROOT / "arp" / "research" / "match_graph.py")
    assert not any(mod == "arp.golden_set" or mod.startswith("arp.golden_set.") for mod in mods)
