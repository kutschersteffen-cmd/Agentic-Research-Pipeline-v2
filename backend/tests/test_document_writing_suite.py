"""Tests for ARP v2 document writing stack: runtime skills, Prose-CI, Red-Team critic, exemplars, variable brand themes, DOCX/XLSX/PPTX."""

from __future__ import annotations

import io
from pathlib import Path

from docx import Document
from pptx import Presentation

from arp.agent import document_critic, output_formats, prose_lint
from arp.agent.answer_files import render_turn_pptx, render_turn_xlsx
from arp.agent.export_docx import render_turn_docx
from arp.agent.file_style import DOCUMENT_THEMES, resolve_theme
from arp.agent.skills import load_skills, match_skill
from arp.runtime.container import wire


def test_new_document_runtime_skills_load_and_trigger_cleanly() -> None:
    wire()
    loaded = load_skills()
    ids = {s.id for s in loaded}
    assert {"doc-coauthoring-report", "presentation-making", "internal-memo-comms"} <= ids

    assert match_skill("Bitte erstelle einen Kundenreport für Q1", loaded).id == "doc-coauthoring-report"
    assert match_skill("Baue eine Kundenpräsentation als Pitch Deck", loaded).id == "presentation-making"
    assert match_skill("Schreibe ein internes Memo als 3P Update", loaded).id == "internal-memo-comms"


def test_prose_ci_catches_de_en_slop_glossary_register_and_passes_gold_standard() -> None:
    bad_de = (
        "Es lässt sich festhalten, dass stewardiq maßgeblich eine ganzheitliche Lösung bietet! "
        "Das ist nicht nur schnell, sondern auch robust. Kannst du das prüfen?"
    )
    rep = prose_lint.lint_prose(
        bad_de,
        lang="German",
        expected_sections=("Kernaussage", "Erklärungen & Hausposition", "Details, Evidenz & Zahlen"),
        audience="external",
    )
    rules = {f.rule for f in rep.findings}
    assert not rep.passed
    assert {"anti_slop", "not_x_but_y", "exclamation_mark", "glossary_casing", "external_register_de"} <= rules

    exemplar = output_formats.load_exemplar("executive_brief", "German")
    assert exemplar is not None and "## Kernaussage" in exemplar
    good = prose_lint.lint_prose(
        exemplar,
        lang="German",
        expected_sections=("Kernaussage", "Erklärungen & Hausposition", "Details, Evidenz & Zahlen"),
    )
    assert good.passed, f"Gold-standard exemplar failed Prose-CI: {good.findings}"


def test_slide_qa_and_red_team_critic_detect_overflow_and_blind_spots() -> None:
    slide_issues = prose_lint.lint_slides([
        {"title": "Voting Overview", "body": "word " * 95},
        {"title": "Meta and Alphabet drove 92% of against-management votes", "body": "Concise evidence."},
    ])
    slide_rules = {f.rule for f in slide_issues}
    assert {"slide_word_overflow", "slide_topic_headline"} <= slide_rules

    draft = (
        "## Kernaussage\n"
        "Following our engagement, Meta Platforms changed its policy.\n\n"
        "## Erklärungen & Hausposition\n"
        "Meta Platforms stimmte zu.\n\n"
        "## Details, Evidenz & Zahlen\n"
        "Meta Platforms: 6 Gegenstimmen."
    )
    crit = document_critic.critique_draft(
        draft,
        format_id="rfp_answer",
        lang="German",
        audience="external",
        companies=["Meta Platforms", "Alphabet Inc."],
    )
    assert not crit.passed
    assert any("Alphabet Inc." in s for s in crit.blind_spots)
    assert crit.red_team_prompt and "skeptical" in crit.red_team_prompt.casefold()


def test_variable_brand_themes_docx_template_xlsx_formulas_and_pptx_pitch(tmp_path: Path) -> None:
    assert {"arp_house", "committee_print", "client_clean", "client_pitch"} <= set(DOCUMENT_THEMES)
    custom = resolve_theme(
        {"document_theme": "client_pitch", "brand_tokens": {"ink": "#112233", "accent": "#cc5500", "brand_label": "Acme Client Pitch", "line": "invalid"}},
    )
    assert custom.name == "client_pitch"
    assert custom.ink == "#112233"
    assert custom.accent == "#CC5500"
    assert custom.line == DOCUMENT_THEMES["client_pitch"].line  # invalid hex ignored safely
    assert custom.brand_label == "Acme Client Pitch"

    payload = {
        "question": "Big Tech Governance Voting 2024–2026",
        "route": "read",
        "capability": "query_votes",
        "output_format": "executive_brief",
        "document_theme": "client_pitch",
        "brand_tokens": {"ink": "#102A43", "accent": "#1D4ED8", "brand_label": "Acme Advisory Pitch"},
        "review_notes": ["Confirm client-safe disclosure wording before external distribution."],
        "narrative": "## Kernaussage\n12 von 188 Stimmen gingen gegen das Management (6,4 %).",
        "result": {
            "rows": [
                {"company": "Meta Platforms", "against_management": 6, "items": 59, "pct_against": 10.2},
                {"company": "Alphabet Inc.", "against_management": 5, "items": 49, "pct_against": 10.2},
                {"company": "NVIDIA Corp.", "against_management": 1, "items": 48, "pct_against": 2.1},
                {"company": "Apple Inc.", "against_management": 0, "items": 32, "pct_against": 0.0},
            ],
        },
    }

    # DOCX with variable tokens + custom template file
    tpl_path = tmp_path / "corp_template.docx"
    Document().save(str(tpl_path))
    docx_bytes = render_turn_docx(payload, template_path=tpl_path)
    assert docx_bytes[:2] == b"PK"
    doc = Document(io.BytesIO(docx_bytes))
    full_text = "\n".join(p.text for p in doc.paragraphs)
    assert "Acme Advisory Pitch" in full_text
    assert "Confirm client-safe disclosure wording" in full_text

    # XLSX with real live =SUM() formulas + zero formula errors + Sources & Audit tab
    xlsx_bytes = render_turn_xlsx(payload)
    audit = prose_lint.audit_workbook_formulas(xlsx_bytes)
    assert audit["ok"] is True
    assert audit["formula_count"] >= 2  # against_management + items SUM formulas (pct_against skipped!)
    assert "Sources & Audit" in audit["sheets"]

    # PPTX pitch deck with variable brand tokens
    pptx_bytes = render_turn_pptx(payload)
    prs = Presentation(io.BytesIO(pptx_bytes))
    subtitle_text = "\n".join(s.text for s in prs.slides[0].shapes if s.has_text_frame)
    assert "Acme Advisory Pitch" in subtitle_text
