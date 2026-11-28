"""Dual-Layer FIR VOICE Layer B Narrative Builder, E8 Style Gate, Anonymisation & Export (M4 Feature F31, Rules R1 & R7)."""

from __future__ import annotations

import hashlib
import io
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text

from arp.db.session import transaction
from arp.schemas.common import new_id
from arp.storage.stewardship_models import StwReportRunModel

SUPPORTED_FRAMEWORKS: tuple[str, ...] = (
    "fir_voice",
    "case_study",
    "uksc_pdca",
    "client_brief",
    "uksc",
    "srd2",
    "sfdr",
)

_E8_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "overclaiming",
        re.compile(
            r"\b(forced management to guarantee|forced management|directly forced the board|we made the company|compelled the board)\b",
            re.IGNORECASE,
        ),
        "Remove overclaiming or coercive attribution language",
    ),
    (
        "unsupported_claim",
        re.compile(
            r"\b(solely caused(?: by us)?|single-handedly achieved|directly caused by our engagement|100% aligned|completely eliminated|always outperforms)\b",
            re.IGNORECASE,
        ),
        "FIR VOICE prohibits unverified sole-causality or absolute claims",
    ),
    (
        "regulated_term",
        re.compile(
            r"\b(guaranteed net-zero|guaranteed|guarantee|risk-free|certain to achieve|will definitely|ensure returns|zero emissions risk|zero risk)\b",
            re.IGNORECASE,
        ),
        "Remove regulated guarantee or risk-free performance language",
    ),
    (
        "promotional",
        re.compile(
            r"\b(world-leading|best-in-class|unmatched impact|revolutionary stewardship|industry-best|unrivalled)\b",
            re.IGNORECASE,
        ),
        "Remove promotional superlatives",
    ),
    (
        "legal_advice",
        re.compile(
            r"\b(legally binding commitment|fiduciary breach proven|guaranteed regulatory compliance|constitutes legal advice|legal breach)\b",
            re.IGNORECASE,
        ),
        "Avoid legal conclusions outside verified counsel review",
    ),
)


def run_e8_style_check(content: str) -> dict[str, Any]:
    """Deterministic E8 Style Check across all 5 compliance categories. Never silently rewrites text."""
    from arp.stewardship import style as style_mod

    text_val = content or ""
    flags: list[dict[str, Any]] = []
    seen_spans: set[tuple[int, int, str]] = set()

    def _line_and_context(start: int, end: int) -> tuple[int, str]:
        line_no = text_val.count("\n", 0, start) + 1
        ctx_start = max(0, start - 30)
        ctx_end = min(len(text_val), end + 30)
        return line_no, text_val[ctx_start:ctx_end].strip()

    # 1. Canonical blocklist from arp.stewardship.style.load_blocklist() (supports runtime monkeypatching)
    try:
        bl = style_mod.load_blocklist()
        phrases = bl.get("phrases", []) if isinstance(bl, dict) else []
    except Exception:
        phrases = []
    for entry in phrases:
        if not isinstance(entry, dict):
            continue
        raw_phrase = str(entry.get("phrase") or "").strip()
        if not raw_phrase:
            continue
        cat = str(entry.get("category") or "other")
        sugg = str(entry.get("suggestion") or "Use factual, non-promissory language.")
        pat = re.compile(rf"\b{re.escape(raw_phrase)}\b", re.IGNORECASE)
        for match in pat.finditer(text_val):
            key = (match.start(), match.end(), cat)
            if key in seen_spans:
                continue
            seen_spans.add(key)
            line_no, ctx = _line_and_context(match.start(), match.end())
            flags.append(
                {
                    "category": cat,
                    "phrase": raw_phrase,
                    "match": match.group(0),
                    "suggestion": sugg,
                    "message": sugg,
                    "line": line_no,
                    "start": match.start(),
                    "end": match.end(),
                    "context": ctx,
                }
            )

    # 2. Supplementary built-in regex rules
    for category, pattern, message in _E8_RULES:
        for match in pattern.finditer(text_val):
            key = (match.start(), match.end(), category)
            if key in seen_spans:
                continue
            seen_spans.add(key)
            line_no, ctx = _line_and_context(match.start(), match.end())
            flags.append(
                {
                    "category": category,
                    "phrase": match.group(0),
                    "match": match.group(0),
                    "suggestion": message,
                    "message": message,
                    "line": line_no,
                    "start": match.start(),
                    "end": match.end(),
                    "context": ctx,
                }
            )

    flags.sort(key=lambda f: (f["start"], f["end"]))
    return {
        "status": "clean" if not flags else "flagged",
        "clean": not flags,
        "flag_count": len(flags),
        "flags": flags,
        "text": text_val,
        "original_text_unchanged": True,
    }


def anonymise_text(content: str, entities: list[dict[str, str | None]]) -> str:
    """Replace issuer names, tickers, LEIs, and ISINs with deterministic anonymous labels (Issuer A, Issuer B, ...)."""
    out = content
    for idx, ent in enumerate(entities):
        label = f"Issuer {chr(65 + (idx % 26))}" if idx < 26 else f"Issuer {idx + 1}"
        tokens = [ent.get("issuer_name"), ent.get("ticker"), ent.get("lei"), ent.get("isin")]
        for tok in sorted([t.strip() for t in tokens if t and t.strip()], key=len, reverse=True):
            out = re.sub(re.escape(tok), label, out, flags=re.IGNORECASE)
    return out


def _render_layer_b_sections(
    rows: list[dict[str, Any]],
    active_toggles: dict[str, bool],
    fw_title: str,
    client_id: str | None,
    derived_cat: str,
) -> tuple[list[dict[str, str]], list[str]]:
    section_blocks: list[dict[str, str]] = [
        {
            "id": "overview",
            "title": fw_title,
            "body": f"Scope: {'Client Mandate ' + client_id if client_id else 'House Truth'} · Currency: EUR · Records: {len(rows)} · Derived VOICE Category: {derived_cat}",
        }
    ]
    md_parts: list[str] = [f"# {fw_title}", section_blocks[0]["body"]]

    if active_toggles["engagement"]:
        lines = ["## 1. Engagement Scope & Objectives"]
        for r in rows:
            level_str = (
                f"Level {r['reportable_influence_level']}"
                if r.get("reportable_influence_level") is not None
                else "Pending Four-Eyes Validation (Masked)"
            )
            lines.append(
                f"- {r.get('issuer_name')}: {r.get('objective_description') or 'Engagement objective'} "
                f"({r.get('derived_voice_category')}, {level_str}; gate: {r.get('reporting_gate_status')})."
            )
        txt_s = "\n".join(lines)
        md_parts.append(txt_s)
        section_blocks.append({"id": "engagement", "title": "1. Engagement Scope & Objectives", "body": txt_s})

    if active_toggles["voting"]:
        total_votes = sum(int(r.get("linked_votes_count") or 0) for r in rows)
        against = sum(int(r.get("votes_against_mgmt") or 0) for r in rows)
        accessions = sorted({str(r["sec_npx_accessions"]) for r in rows if r.get("sec_npx_accessions")})
        txt_s = (
            "## 2. Verified Proxy Voting (SEC Form N-PX)\n"
            f"Linked resolutions: {total_votes} ({against} votes against management). "
            f"Verified accessions: {', '.join(accessions) if accessions else 'None linked'}."
        )
        md_parts.append(txt_s)
        section_blocks.append({"id": "voting", "title": "2. Verified Proxy Voting (SEC Form N-PX)", "body": txt_s})

    if active_toggles["escalation"]:
        max_step = max((int(r.get("current_escalation_step") or 1) for r in rows), default=1)
        txt_s = (
            "## 3. Escalation Discipline\n"
            f"Active engagements tracked across the 6-step escalation ladder (highest active step: Step {max_step})."
        )
        md_parts.append(txt_s)
        section_blocks.append({"id": "escalation", "title": "3. Escalation Discipline", "body": txt_s})

    if active_toggles["evidence_triad"]:
        lines = ["## 4. 3-Part Evidence Triad & External Confounders"]
        for r in rows:
            is_held = r.get("reporting_gate_status") in ("HELD - PENDING VALIDATION", "REVISION REQUESTED")
            rationale = (
                "Held pending Four-Eyes validation"
                if is_held
                else (r.get("influence_rationale") or "Pending assessment")
            )
            confounders = (
                "Held pending Four-Eyes validation"
                if is_held
                else (r.get("external_confounders") or "None noted")
            )
            lines.append(
                f"- {r.get('issuer_name')}: Outputs={r.get('triad_investor_outputs') or 'Recorded'}; "
                f"Outcomes={r.get('triad_verifiable_outcomes') or 'Recorded'}; "
                f"External Confounders={confounders}; "
                f"Rationale={rationale}."
            )
        txt_s = "\n".join(lines)
        md_parts.append(txt_s)
        section_blocks.append({"id": "evidence_triad", "title": "4. 3-Part Evidence Triad & External Confounders", "body": txt_s})

    if active_toggles["peer_benchmark"]:
        txt_s = (
            "## 5. Sector & Peer Benchmark Context\n"
            "Engagement milestones are evaluated relative to regional transition feasibility ratings (EU, US, China)."
        )
        md_parts.append(txt_s)
        section_blocks.append({"id": "peer_benchmark", "title": "5. Sector & Peer Benchmark Context", "body": txt_s})

    return section_blocks, md_parts


def _resolve_derived_category(rows: list[dict[str, Any]]) -> str:
    cats = {str(r.get("derived_voice_category") or "") for r in rows}
    for candidate in ("Transformation", "Contributory", "Signal"):
        if candidate in cats:
            return candidate
    return "Pending Assessment"


def build_layer_b_narrative(
    dsn: str,
    *,
    framework: str = "fir_voice",
    toggles: dict[str, bool] | None = None,
    client_id: str | None = None,
    scope: str | None = None,
) -> dict[str, Any]:
    """Build deterministic 5-part Layer B stewardship narrative from ``v_voice_layer_a_external`` (held L3+ strictly masked)."""
    fw = framework.strip().lower()
    if fw not in SUPPORTED_FRAMEWORKS:
        raise ValueError(f"Unsupported framework {framework!r}. Valid: {SUPPORTED_FRAMEWORKS}")

    raw_t = toggles or {}
    active_toggles = {
        "engagement": bool(raw_t.get("engagement", raw_t.get("include_engagement", True))),
        "voting": bool(raw_t.get("voting", raw_t.get("include_voting", True))),
        "escalation": bool(raw_t.get("escalation", raw_t.get("include_escalation", True))),
        "evidence_triad": bool(raw_t.get("evidence_triad", raw_t.get("include_evidence_triad", True))),
        "peer_benchmark": bool(raw_t.get("peer_benchmark", raw_t.get("include_peer_benchmark", False))),
        "anonymise": bool(raw_t.get("anonymise", False)),
    }

    extra_identifiers: dict[str, dict[str, str | None]] = {}
    with transaction(dsn) as session:
        rows = [
            dict(r)
            for r in session.execute(
                text("SELECT * FROM v_voice_layer_a_external ORDER BY case_id, objective_id")
            ).mappings().all()
        ]
        if scope and scope.strip():
            sc = scope.strip().lower()
            scoped = [
                r
                for r in rows
                if str(r.get("company_uuid") or r.get("company_id") or "").lower() == sc
                or str(r.get("case_id") or "").lower() == sc
            ]
            if scoped:
                rows = scoped
        cids = sorted({str(r.get("company_uuid") or r.get("company_id")) for r in rows if r.get("company_uuid") or r.get("company_id")})
        if cids:
            id_rows = session.execute(
                text(
                    "SELECT company_id::text AS cid, scheme, value FROM company_identifiers "
                    "WHERE company_id::text = ANY(:cids) AND valid_to IS NULL"
                ),
                {"cids": cids},
            ).mappings().all()
            for ir in id_rows:
                slot = extra_identifiers.setdefault(ir["cid"], {})
                sch = str(ir["scheme"] or "").lower()
                if sch in ("lei", "isin", "ticker"):
                    slot[sch] = str(ir["value"])

    entities: list[dict[str, str | None]] = []
    seen_ent: set[str] = set()
    for r in rows:
        cid_s = str(r.get("company_uuid") or r.get("company_id") or r.get("issuer_name") or "")
        if cid_s in seen_ent:
            continue
        seen_ent.add(cid_s)
        ex = extra_identifiers.get(cid_s, {})
        entities.append(
            {
                "issuer_name": r.get("issuer_name"),
                "lei": r.get("lei") or ex.get("lei"),
                "isin": r.get("isin") or ex.get("isin"),
                "ticker": ex.get("ticker"),
            }
        )

    fw_headers = {
        "fir_voice": "FIR VOICE Stewardship Outcome Brief",
        "case_study": "Institutional Stewardship Case Study",
        "uksc_pdca": "UK Stewardship Code (PDCA) Reporting Narrative",
        "client_brief": "Client Stewardship Mandate Brief",
        "uksc": "UK Stewardship Code (UKSC) Reporting Narrative",
        "srd2": "EU Shareholder Rights Directive II (SRD II) Engagement Disclosure",
        "sfdr": "SFDR Principal Adverse Impact (PAI) Stewardship Brief",
    }

    derived_cat = _resolve_derived_category(rows)
    section_blocks, md_parts = _render_layer_b_sections(rows, active_toggles, fw_headers[fw], client_id, derived_cat)

    markdown = "\n\n".join(md_parts)
    if active_toggles["anonymise"]:
        markdown = anonymise_text(markdown, entities)
        for blk in section_blocks:
            blk["title"] = anonymise_text(blk["title"], entities)
            blk["body"] = anonymise_text(blk["body"], entities)

    style = run_e8_style_check(markdown)
    masked_count = sum(
        1 for r in rows if r.get("reporting_gate_status") in ("HELD - PENDING VALIDATION", "REVISION REQUESTED")
    )
    return {
        "framework": fw,
        "currency": "EUR",
        "client_id": client_id,
        "derived_voice_category": derived_cat,
        "toggles": active_toggles,
        "row_count": len(rows),
        "masked_l3_count": masked_count,
        "sections": section_blocks,
        "blocks": section_blocks,
        "markdown": markdown,
        "e8_style": style,
    }


def ratify_layer_b_report(
    dsn: str,
    *,
    markdown: str,
    framework: str,
    toggles: dict[str, bool],
    ratified_by: str,
    client_id: str | None = None,
    export_format: str = "md",
) -> dict[str, Any]:
    """Server-side E8 re-check and compliance-stamped ``stw_report_runs`` persistence."""
    style = run_e8_style_check(markdown)
    if style["status"] == "flagged":
        raise ValueError(
            f"E8 Style Gate blocks ratification: {style['flag_count']} flagged phrase(s) "
            f"({', '.join(f['category'] for f in style['flags'])})"
        )
    run_id = new_id("rep")
    now = datetime.now(UTC)
    digest = hashlib.sha256(markdown.encode("utf-8")).hexdigest()
    with transaction(dsn) as session:
        session.add(
            StwReportRunModel(
                report_run_id=run_id,
                report_id=run_id,
                client_id=client_id,
                report_layer="layer_b_narrative",
                framework=framework,
                audience="external",
                anonymised=bool(toggles.get("anonymise", False)),
                toggles_json=toggles,
                e8_style_status="clean",
                e8_style_flags=[],
                export_format=export_format if export_format in ("json", "csv", "md", "pdf", "pptx") else "md",
                content_sha256=digest,
                generated_by=ratified_by,
                approved_by=ratified_by,
                ratified_by=ratified_by,
                ratified_at=now,
                status="approved",
            )
        )
    return {
        "report_id": run_id,
        "run_id": run_id,
        "report_run_id": run_id,
        "framework": framework,
        "e8_style_status": "clean",
        "ratified_by": ratified_by,
        "approved_by": ratified_by,
        "ratified_at": now.isoformat(),
        "content_sha256": digest,
    }


def render_minimal_pdf(title: str, body: str) -> bytes:
    """Produce a deterministic, valid PDF 1.4 document with zero external binary dependencies."""
    safe_lines = [line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")[:110] for line in [title, "", *body.splitlines()[:60]]]
    text_ops = ["BT", "/F1 10 Tf", "50 760 Td", "13 TL"]
    for idx, line in enumerate(safe_lines):
        if idx == 0:
            text_ops.append(f"({line}) Tj")
        else:
            text_ops.append(f"T* ({line}) Tj")
    text_ops.append("ET")
    stream = "\n".join(text_ops).encode("latin-1", errors="replace")

    objs: list[bytes] = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        f"4 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objs:
        offsets.append(buf.tell())
        buf.write(obj)
    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return buf.getvalue()


def render_minimal_pptx(title: str, body: str) -> bytes:
    """Produce a valid PPTX deck using python-pptx."""
    from pptx import Presentation

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = title[:120]
    tf = slide.placeholders[1].text_frame
    tf.text = body[:3000]
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def render_layer_b_pdf(markdown: str, title: str = "StewardIQ FIR VOICE Report") -> bytes:
    """Render a Layer B / packet markdown narrative to a valid PDF binary."""
    first_heading = next((ln.lstrip("# ").strip() for ln in markdown.splitlines() if ln.strip().startswith("#")), title)
    return render_minimal_pdf(first_heading or title, markdown)


def render_layer_b_pptx(markdown: str, title: str = "StewardIQ FIR VOICE Report") -> bytes:
    """Render a Layer B narrative to a valid PPTX binary."""
    first_heading = next((ln.lstrip("# ").strip() for ln in markdown.splitlines() if ln.strip().startswith("#")), title)
    return render_minimal_pptx(first_heading or title, markdown)
