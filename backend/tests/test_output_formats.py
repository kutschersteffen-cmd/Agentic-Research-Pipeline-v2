"""Tests for OutputFormatRegistry, ARP dashboard chart selection, OpenUI blocks, and chart PNG export embedding."""

from __future__ import annotations

import base64
import io
import json
import struct
import zlib

from arp.agent import deliverables, output_formats
from arp.agent.answer_files import render_answer


def _tiny_png_b64() -> str:
    """Create a valid 1x1 RGB PNG encoded as base64 without external dependencies."""
    sig = b"\x89PNG\r\n\x1a\n"

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
    idat = chunk(b"IDAT", zlib.compress(b"\x00\x2a\x78\xd6"))
    iend = chunk(b"IEND", b"")
    return base64.b64encode(sig + ihdr + idat + iend).decode("ascii")


def test_catalog_exposes_9_formats_and_15_dashboard_charts() -> None:
    cat = output_formats.catalog_payload()
    assert len(cat["formats"]) == 9
    assert len(cat["charts"]) == 15
    ids = {f["id"] for f in cat["formats"]}
    assert {"executive_brief", "voting_executive_summary", "rfp_answer", "client_voice_report", "deck_storyline"} <= ids
    chart_ids = {c["id"] for c in cat["charts"]}
    assert {"ranking", "bar", "lollipop", "line", "donut", "waffle", "treemap", "heatmap", "diverging", "waterfall", "table"} <= chart_ids


def test_agent_proposes_context_appropriate_format_and_allows_user_override() -> None:
    rfp_prop = output_formats.propose_output(
        "Answer this ESG questionnaire question",
        context={"workspace": "stewardiq", "document": {"kind": "rfp", "id": "11"}},
    )
    assert rfp_prop["proposed_format"] == "rfp_answer"
    assert rfp_prop["disclosure_mode"] == "external"
    assert rfp_prop["format_locked"] is False

    override = output_formats.propose_output(
        "Compare DAX emissions [Output format: Deck Storyline]",
        capability="aggregate_holdings",
    )
    assert override["proposed_format"] == "portfolio_table"
    assert override["selected_format"] == "deck_storyline"
    assert override["format_locked"] is True
    assert override["deck_preset"]["profile"] == "executive"


def test_compatible_charts_follow_data_shape_and_synthesize_dashboard_chart_block() -> None:
    time_charts = output_formats.compatible_charts({"overTime": True, "compared": 1})
    assert "line" in time_charts and "ranking" not in time_charts

    share_charts = output_formats.compatible_charts({"overTime": False, "compared": 2, "additive": True, "splits": True})
    assert {"ranking", "bar", "diverging", "donut", "waffle", "treemap", "stacked", "heatmap", "table"} <= set(share_charts)

    payload = {
        "question": "How did we vote at Meta, Apple, Alphabet and Nvidia?",
        "capability": "query_votes",
        "result": {
            "summary": {"total_items": 234, "against_management_count": 13, "reasons": {"without_published_reason": 13}},
            "rows": [
                {"issuer_name": "ALPHABET INC.", "against_management_count": 6, "total_items": 69, "meeting_date": "2026-06-05"},
                {"issuer_name": "META PLATFORMS, INC.", "against_management_count": 6, "total_items": 74, "meeting_date": "2026-05-27"},
                {"issuer_name": "NVIDIA CORPORATION", "against_management_count": 1, "total_items": 50, "meeting_date": "2026-06-24"},
                {"issuer_name": "APPLE INC.", "against_management_count": 0, "total_items": 41, "meeting_date": "2026-02-24"},
            ],
        },
    }
    proposal = output_formats.propose_output(payload["question"], capability="query_votes", result=payload["result"])
    blocks = deliverables.build_ui_blocks(payload, proposal)
    kinds = [b.kind for b in blocks]
    assert "kpi_grid" in kinds
    assert "dashboard_chart" in kinds
    assert "callout" in kinds  # epistemic notice for 13 without_published_reason
    assert "timeline" in kinds
    assert "data_table" in kinds

    chart_block = next(b for b in blocks if b.kind == "dashboard_chart")
    assert chart_block.data["proposed_chart"] in chart_block.data["allowed_charts"]
    assert "table" in chart_block.data["allowed_charts"]


def test_chart_png_embedding_in_html_docx_pptx_and_rejects_invalid_png() -> None:
    png_b64 = _tiny_png_b64()
    payload = {
        "question": "Top holdings weight comparison",
        "route": "read",
        "narrative": "## Bottom line\nSAP leads the DAX portfolio weight.",
        "output_format": "executive_brief",
        "chart_type": "treemap",
        "chart_images": [
            {"title": "Portfolio Weights", "chart_type": "treemap", "png_base64": f"data:image/png;base64,{png_b64}"},
            {"title": "Malicious", "chart_type": "bar", "png_base64": base64.b64encode(b"<script>alert(1)</script>").decode()},
        ],
        "result": {"rows": [{"company": "SAP SE", "weight_pct": 14.2}, {"company": "Siemens AG", "weight_pct": 10.1}]},
    }
    decoded = deliverables.decode_chart_images(payload)
    assert len(decoded) == 1
    assert decoded[0][0] == "Portfolio Weights"
    assert decoded[0][1] == "treemap"

    html_bytes = render_answer("html", payload)
    assert b"data:image/png;base64," in html_bytes
    assert b"Portfolio Weights (treemap)" in html_bytes
    assert b"alert(1)" not in html_bytes

    md_bytes = render_answer("md", payload)
    assert b"Format: Executive Brief" in md_bytes
    assert b"Chart: treemap" in md_bytes

    json_obj = json.loads(render_answer("json", payload))
    assert json_obj["output_proposal"]["selected_format"] == "executive_brief"

    docx_bytes = render_answer("docx", payload)
    assert docx_bytes[:2] == b"PK"

    pptx_bytes = render_answer("pptx", payload)
    assert pptx_bytes[:2] == b"PK"
    # Verify slide count includes the embedded dashboard chart slide
    from pptx import Presentation

    prs = Presentation(io.BytesIO(pptx_bytes))
    titles = [s.shapes[0].text for s in prs.slides if s.shapes and s.shapes[0].has_text_frame]
    assert any("Portfolio Weights (treemap)" in t for t in titles)


def test_universal_three_part_executive_summary_prompt_rules() -> None:
    brief = output_formats.FORMAT_MAP["executive_brief"]
    assert brief.sections_de == ("Kernaussage", "Erklärungen & Hausposition", "Details, Evidenz & Zahlen")
    assert brief.sections_en == ("Bottom line", "Drivers & house stance", "Details, evidence & figures")

    de_rules = output_formats.prompt_rules(brief, "German")
    assert "## Kernaussage" in de_rules
    assert "## Erklärungen & Hausposition" in de_rules
    assert "## Details, Evidenz & Zahlen" in de_rules
    assert "pro Unternehmen" in de_rules

    en_rules = output_formats.prompt_rules(output_formats.FORMAT_MAP["issuer_dossier"], "English")
    assert "Universal answer principle" in en_rules
    assert "per company/entity" in en_rules

