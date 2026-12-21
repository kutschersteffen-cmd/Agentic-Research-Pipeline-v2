"""Unit tests for executive Word (.docx) export of ARP Agent turns."""
from __future__ import annotations

import io

from docx import Document

from arp.agent.export_docx import render_turn_docx
from arp.api.routers.agent import TurnExportRequest
from arp.api.routers.agent_export import export_turn
from arp.core.auth import Principal


def test_render_turn_docx_builds_complete_executive_brief():
    raw = render_turn_docx({
        "question": "What is our stance on Big Tech governance?\n[Output format: Executive Brief]",
        "route": "code",
        "skill": "voice-portfolio-stewardship",
        "capability": "query_votes",
        "reason": "Synthesized policy, votes, and engagements.",
        "narrative": "## Bottom Line\nAM cast **18 AGAINST** votes (`MTG-2026`).\n- Alphabet: Dual-class\n- Meta: Chair split",
        "narrative_unverified": [],
        "result": {
            "audience": "external",
            "summary": {"total_items": 42, "against_management_count": 18, "override_count": 3},
            "excluded_dialogues_count": 14,
            "masked_l3_count": 2,
            "rows": [
                {"issuer": "Alphabet Inc.", "vote": "FOR", "vs_mgmt": "Against"},
                {"issuer": "Meta Platforms", "vote": "FOR", "vs_mgmt": "Against"},
            ],
        },
    })
    doc = Document(io.BytesIO(raw))
    full_text = "\n".join(p.text for p in doc.paragraphs)
    assert "What is our stance on Big Tech governance?" in full_text
    assert "[Output format:" not in full_text
    assert "Executive Brief" in full_text
    assert "Numbers Verified" in full_text
    assert "External-Safe (audience=external)" in full_text
    assert "Bottom Line" in full_text
    assert "AM cast 18 AGAINST votes (MTG-2026)." in full_text
    assert "14 informational dialogues excluded" in full_text
    assert "2 unvalidated L3+ claims withheld" in full_text
    assert len(doc.tables) == 2  # KPI strip + data table
    assert doc.tables[1].rows[1].cells[0].text == "Alphabet Inc."


def test_export_turn_docx_route_returns_docx_attachment():
    req = TurnExportRequest(
        question="Summarize Apple Inc. stewardship",
        route="read",
        skill="voice-portfolio-stewardship",
        result={"answer_text": "Apple Inc. is at milestone M2."},
    )
    resp = export_turn("docx", req, Principal(user_id="u1", name="Analyst", role="analyst"))
    assert resp.media_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert "arp-answer.docx" in resp.headers["Content-Disposition"]
    doc = Document(io.BytesIO(resp.body))
    assert any("Apple Inc. is at milestone M2." in p.text for p in doc.paragraphs)
