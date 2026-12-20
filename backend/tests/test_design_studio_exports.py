"""Tests for Design Studio Markdown spec (ESMA Annex III) & Executive Report exports (PR 4)."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from arp.api.deps import settings_dep
from arp.api.main import app
from arp.config import Settings
from arp.domains.transition.framework_exports import (
    render_company_report_md,
    render_framework_spec_md,
)
from arp.domains.transition.frameworks import seed_document


def test_render_framework_spec_md_includes_esma_annex_iii() -> None:
    fw = {
        **seed_document(),
        "esma_disclosures": {
            "objective": "Assess 1.5C corporate transition credibility.",
            "methodology_version": "v2.1 (2026)",
            "data_sources": "Audited annual filings, CDP, TPI.",
            "limitations": "Scope 3 Cat 15 relies on sector proxies where unreported.",
            "update_frequency": "Annual",
            "conflict_statement": "Zero issuer-paid fees; independent institutional research.",
        },
    }
    md = render_framework_spec_md(fw)
    assert "# Climate transition (v1)" in md
    assert "## ESMA Annex III Disclosures" in md
    assert "Assess 1.5C corporate transition credibility." in md
    assert "Zero issuer-paid fees" in md


def test_render_company_report_md_includes_components_and_trace() -> None:
    fw = seed_document()
    detail = {
        "issuer_ref": "isin_DE0007037129",
        "company": "RWE AG",
        "sector": "Power",
        "region": "European Union",
        "final_score": 72.5,
        "grade": "B",
        "conclusion": "Credible, execution constrained",
        "components": [{"id": "ambition", "name": "Ambition", "weight": 25, "score": 82.0}],
        "rules": [{"index": 0, "text": "Any pillar = partly -> Cap at 70", "fired": True, "score_before": 78.0, "score_after": 70.0}],
    }
    md = render_company_report_md(fw, detail)
    assert "# Executive Assessment Report — RWE AG" in md
    assert "| Ambition | 25 | 82.0 |" in md
    assert "[FIRED] Any pillar = partly -> Cap at 70" in md


def test_report_md_needs_a_token_in_local_mode(tmp_path) -> None:  # AC-3b
    users = tmp_path / "users.json"
    users.write_text(json.dumps({"users": [{"token": "ta", "user_id": "u", "name": "A", "role": "analyst"}]}))
    app.dependency_overrides.clear()  # an autouse fixture signs everyone in
    app.dependency_overrides[settings_dep] = lambda: Settings(users_file=users, auth_mode="local")
    try:
        r = TestClient(app).get("/api/design-studio/frameworks/fw_climate_transition/companies/x/report.md")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 401


def test_spec_md_prints_no_paradigm() -> None:
    fw = {**seed_document(), "scoring": {**seed_document()["scoring"], "paradigm": "powermean"}}
    md = render_framework_spec_md(fw)
    assert "Paradigm" not in md and "powermean" not in md
