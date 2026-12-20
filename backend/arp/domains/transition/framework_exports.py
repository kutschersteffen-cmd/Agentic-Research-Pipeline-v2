"""The Markdown a framework exports: its methodology spec (with the ESMA Annex III disclosures) and one company's
assessment report. Pure functions over the stored documents; the routes in `design_studio*.py` serve them."""

from __future__ import annotations

from typing import Any


def render_framework_spec_md(framework: dict[str, Any]) -> str:
    scoring = framework.get("scoring") or {}
    scale = scoring.get("scale_config") or {"min": 0.0, "max": 100.0, "unit": "%"}
    esma = framework.get("esma_disclosures") or {}
    lines = [
        f"# {framework.get('name', 'Methodology Specification')} (v{framework.get('version', 1)})",
        "",
        f"- **Framework ID:** `{framework.get('framework_id', '')}`",
        f"- **Status:** `{framework.get('status', 'draft')}`",
        f"- **Architecture:** `{scoring.get('architecture', 'pillar')}` · **Paradigm:** `{scoring.get('paradigm', 'weighted')}`",
        f"- **Rating Scale:** `{scale.get('min', 0)}` to `{scale.get('max', 100)}` {scale.get('unit', '%')}",
        f"- **Standards:** {', '.join(framework.get('standards') or []) or '—'}",
        f"- **Sectors:** {', '.join(framework.get('sectors') or []) or '—'}",
        "",
        "## Rating Scale Bands",
        "| Grade | Minimum | Description |",
        "| --- | ---: | --- |",
    ]
    for g in scoring.get("grades") or []:
        lines.append(f"| {g.get('grade', '')} | {g.get('min', 0)} | {g.get('description') or '—'} |")
    lines.extend(["", "## ESMA Annex III Disclosures"])
    esma_fields = [
        ("Objective", esma.get("objective")),
        ("Methodology Version", esma.get("methodology_version")),
        ("Data Sources", esma.get("data_sources")),
        ("Limitations & Assumptions", esma.get("limitations")),
        ("Update Frequency", esma.get("update_frequency")),
        ("Conflicts of Interest", esma.get("conflict_statement")),
    ]
    for label, val in esma_fields:
        lines.append(f"- **{label}:** {val or '_Not yet documented_'}")
    return "\n".join(lines) + "\n"


def render_company_report_md(framework: dict[str, Any], detail: dict[str, Any]) -> str:
    lines = [
        f"# Executive Assessment Report — {detail.get('company', detail.get('issuer_ref', 'Issuer'))}",
        "",
        f"- **Framework:** {framework.get('name', '')} (`v{framework.get('version', 1)}`)",
        f"- **Issuer Ref:** `{detail.get('issuer_ref', '')}` · **Sector:** {detail.get('sector') or '—'} · **Region:** {detail.get('region') or '—'}",
        f"- **Final Score:** **{detail.get('final_score', '—')}** · **Grade:** **{detail.get('grade') or '—'}**",
        f"- **Conclusion:** {detail.get('conclusion') or '—'}",
        "",
        "## Component Breakdown",
        "| Component | Weight | Score |",
        "| --- | ---: | ---: |",
    ]
    for comp in detail.get("components") or []:
        lines.append(f"| {comp.get('name', comp.get('id', ''))} | {comp.get('weight', 0)} | {comp.get('score', '—')} |")
    lines.extend(["", "## Rule & Glass-Box Trace"])
    for rule in detail.get("rules") or []:
        marker = "FIRED" if rule.get("fired") else "pass"
        lines.append(f"- [{marker}] {rule.get('text', '')} ({rule.get('score_before')} → {rule.get('score_after')})")
    return "\n".join(lines) + "\n"
