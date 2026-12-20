"""Tests for Design Studio Markdown spec (ESMA Annex III) & Executive Report exports (PR 4)."""

from __future__ import annotations

from arp.domains.transition.frameworks import seed_document
from arp.domains.transition.scoring_architectures import (
    render_company_report_md,
    render_framework_spec_md,
)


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
