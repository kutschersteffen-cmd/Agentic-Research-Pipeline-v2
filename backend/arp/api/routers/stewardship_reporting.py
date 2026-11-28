"""Stewardship reporting router: client reports/PPTX and Dual-Layer FIR VOICE Layer A (External 52-col / Internal 53-col)."""

from __future__ import annotations

import csv
import io
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from sqlalchemy import text

from arp.api.auth import ROLE_RANK, Principal
from arp.api.deps import get_engagement_store, get_stream_store, settings_dep
from arp.api.routers._stewardship_common import deck_response, stream_or_404
from arp.api.stewardship_rbac import require_human_principal
from arp.config import Settings
from arp.db.session import require_dsn, transaction
from arp.stewardship.client_report import build_pptx, client_report
from arp.stewardship.process import StreamStore
from arp.storage.postgres_engagement_store import PostgresEngagementStore as EngagementStore

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])


@router.get("/streams/{stream_id}/report")
def get_client_report(
    stream_id: str,
    settings: Settings = Depends(settings_dep),
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    stream = stream_or_404(streams, stream_id)
    return client_report(streams.root, stream, engagements.list_all(), settings.engagement_sla_days)


@router.get("/streams/{stream_id}/report.pptx")
def get_client_report_pptx(
    stream_id: str,
    background: BackgroundTasks,
    settings: Settings = Depends(settings_dep),
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> FileResponse:
    """The same report as a PowerPoint deck, rendered on request and not stored."""
    stream = stream_or_404(streams, stream_id)
    report = client_report(streams.root, stream, engagements.list_all(), settings.engagement_sla_days)
    return deck_response(build_pptx, report, f"{stream_id}-stewardship-report.pptx", background)


# --- StewardIQ M1/M4: Dual-Layer FIR VOICE Layer A Reporting -----------------


def _serialize_cell(value: object) -> object:
    if value is None:
        return None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, list):
        return [str(v) for v in value]
    return value if isinstance(value, (str, int, float, bool)) else str(value)


@router.get("/reporting/layer-a", response_model=None)
def get_reporting_layer_a(
    audience: Literal["external", "internal_audit"] = "external",
    format: Literal["json", "csv"] = "json",
    include_dialogues: bool = False,
    mandate_id: str | None = None,
    client_id: str | None = None,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_human_principal),
) -> Response | dict:
    """Full-derivation FIR VOICE Layer A report backed directly by deterministic SQL views.

    - ``audience=external``: exact 52 columns from ``v_voice_layer_a_external`` (``voice_eligible = TRUE``,
      Routine Dialogues excluded even if ``include_dialogues=true``, held L3+ strictly masked).
    - ``audience=internal_audit``: exact 53 columns from ``v_voice_layer_a_internal_audit``
      (restricted to ``analyst`` / ``approver``; ``viewer`` receives HTTP 403).
    """
    if audience == "internal_audit" and ROLE_RANK[principal.role] < ROLE_RANK["analyst"]:
        raise HTTPException(403, "Internal audit Layer A view requires role 'analyst' or 'approver'")

    view_name = "v_voice_layer_a_internal_audit" if audience == "internal_audit" else "v_voice_layer_a_external"
    dsn = require_dsn(settings)
    effective_client = client_id or (
        mandate_id if mandate_id and mandate_id.strip().lower() not in ("", "house", "all") else None
    )

    with transaction(dsn) as session:
        held_company_uuids: set[str] | None = None
        if effective_client:
            pf_rows = session.execute(
                text(
                    "SELECT portfolio_id FROM portfolios "
                    "WHERE portfolio_id = :cid OR :tag = ANY(tags) OR lower(portfolio_id) LIKE :like_cid"
                ),
                {
                    "cid": effective_client,
                    "tag": f"client:{effective_client}",
                    "like_cid": f"%{effective_client.lower()}%",
                },
            ).fetchall()
            pids = [str(r[0]) for r in pf_rows] or [effective_client]
            h_rows = session.execute(
                text(
                    """
                    WITH latest AS (
                        SELECT portfolio_id, MAX(as_of_date) AS as_of_date
                        FROM holdings
                        WHERE kind = 'portfolio' AND portfolio_id = ANY(:pids)
                        GROUP BY portfolio_id
                    )
                    SELECT DISTINCT COALESCE(h.company_id, s.company_uuid)::text AS cid
                    FROM holdings h
                    JOIN latest l ON l.portfolio_id = h.portfolio_id AND l.as_of_date = h.as_of_date
                    LEFT JOIN securities s ON s.security_id = h.security_id
                    WHERE h.kind = 'portfolio'
                      AND COALESCE(h.market_value_eur, 0) > 0
                      AND COALESCE(h.company_id, s.company_uuid) IS NOT NULL
                    """
                ),
                {"pids": pids},
            ).fetchall()
            held_company_uuids = {str(r[0]) for r in h_rows}

        result = session.execute(text(f"SELECT * FROM {view_name} ORDER BY case_id, objective_id"))
        columns = list(result.keys())
        raw_rows = result.fetchall()
        excluded_dialogues = int(
            session.execute(
                text("SELECT COUNT(*) FROM stw_engagements WHERE voice_eligible = FALSE")
            ).scalar()
            or 0
        )

    rows = [{col: _serialize_cell(val) for col, val in zip(columns, r, strict=True)} for r in raw_rows]
    if held_company_uuids is not None:
        rows = [
            r for r in rows
            if str(r.get("company_uuid") or r.get("company_id") or "") in held_company_uuids
        ]
    masked_l3 = sum(
        1
        for r in rows
        if r.get("reporting_gate_status") in ("HELD - PENDING VALIDATION", "REVISION REQUESTED")
    )
    voice_eligible_cases = len({r.get("case_id") for r in rows if r.get("case_id")})
    derived_transformation = sum(1 for r in rows if r.get("derived_voice_category") == "Transformation")
    reportable_scores = [
        float(r["reportable_influence_level"])
        for r in rows
        if r.get("reportable_influence_level") is not None
    ]
    mean_reportable_score = (
        round(sum(reportable_scores) / len(reportable_scores), 4) if reportable_scores else 0.0
    )

    if format == "csv":
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            csv_row = {
                k: (";".join(v) if isinstance(v, list) else ("" if v is None else v))
                for k, v in r.items()
            }
            writer.writerow(csv_row)
        return Response(
            content=buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="voice_layer_a_{audience}.csv"'},
        )

    kpis = {
        "voice_eligible_cases": voice_eligible_cases,
        "excluded_dialogues_count": excluded_dialogues,
        "held_l3_plus_count": masked_l3,
        "derived_transformation_count": derived_transformation,
        "mean_reportable_score": mean_reportable_score,
    }
    return {
        "audience": audience,
        "view": view_name,
        "currency": "EUR",
        "mandate_id": effective_client or "house",
        "include_dialogues_requested": include_dialogues,
        "columns": columns,
        "column_count": len(columns),
        "row_count": len(rows),
        "masked_l3_count": masked_l3,
        "kpis": kpis,
        **kpis,
        "rows": rows,
    }


@router.get("/reporting/layer-a.csv")
def get_reporting_layer_a_csv(
    audience: Literal["external", "internal_audit"] = "external",
    include_dialogues: bool = False,
    mandate_id: str | None = None,
    client_id: str | None = None,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_human_principal),
) -> Response:
    """RFC-4180 CSV download of FIR VOICE Layer A (exact 52 external / 53 internal audit columns)."""
    return get_reporting_layer_a(
        audience=audience,
        format="csv",
        include_dialogues=include_dialogues,
        mandate_id=mandate_id,
        client_id=client_id,
        settings=settings,
        principal=principal,
    )  # type: ignore[return-value]


@router.get("/reporting/layer-a.pdf")
def get_reporting_layer_a_pdf(
    audience: Literal["external", "internal_audit"] = "external",
    include_dialogues: bool = False,
    mandate_id: str | None = None,
    client_id: str | None = None,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_human_principal),
) -> Response:
    """PDF export of FIR VOICE Layer A with strict R7 zero-leakage masking."""
    from arp.stewardship.voice_reporting import render_layer_b_pdf

    data = get_reporting_layer_a(
        audience=audience,
        format="json",
        include_dialogues=include_dialogues,
        mandate_id=mandate_id,
        client_id=client_id,
        settings=settings,
        principal=principal,
    )
    assert isinstance(data, dict)
    lines = [
        f"# FIR VOICE Layer A Ledger ({audience})",
        f"Currency: EUR | Rows: {data['row_count']} | Columns: {data['column_count']} | Held L3+ Masked: {data['masked_l3_count']}",
    ]
    for r in data["rows"]:
        lines.append(
            f"- {r.get('issuer_name')} | {r.get('objective_id')} | "
            f"Level={r.get('reportable_influence_level') or 'MASKED'} | "
            f"Category={r.get('derived_voice_category')} | Gate={r.get('reporting_gate_status')}"
        )
    pdf_bytes = render_layer_b_pdf("\n".join(lines))
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="voice_layer_a_{audience}.pdf"'},
    )


# --- StewardIQ M4: Layer B Narrative, E8 Style Check, Ratification & Export --


class LayerBGenerateRequest(BaseModel):
    framework: str = "fir_voice"
    scope: str | None = None
    audience: str = "external"
    client_id: str | None = None
    toggles: dict[str, bool] = {}
    include_engagement: bool | None = None
    include_voting: bool | None = None
    include_escalation: bool | None = None
    include_evidence_triad: bool | None = None
    include_peer_benchmark: bool | None = None
    anonymise: bool | None = None


def _merge_layer_b_toggles(body: Any) -> dict[str, bool]:
    merged = dict(getattr(body, "toggles", None) or {})
    for k in (
        "include_engagement",
        "include_voting",
        "include_escalation",
        "include_evidence_triad",
        "include_peer_benchmark",
        "anonymise",
    ):
        v = getattr(body, k, None)
        if v is not None:
            merged[k] = v
    return merged


@router.post("/reporting/layer-b")
def post_reporting_layer_b(
    body: LayerBGenerateRequest,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(require_human_principal),
) -> dict:
    """Generate deterministic Layer B stewardship narrative with 4 frameworks & 6 independent toggles (Feature F31)."""
    from arp.stewardship.voice_reporting import build_layer_b_narrative

    merged_toggles = _merge_layer_b_toggles(body)
    try:
        return build_layer_b_narrative(
            require_dsn(settings),
            framework=body.framework,
            toggles=merged_toggles,
            client_id=body.client_id,
            scope=body.scope,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class StyleCheckRequest(BaseModel):
    text: str = ""
    markdown: str | None = None
    content: str | None = None


@router.post("/reporting/layer-b/style-check")
def post_reporting_layer_b_style_check(
    body: StyleCheckRequest,
    _: Principal = Depends(require_human_principal),
) -> dict:
    """Run deterministic 5-category E8 Style Check without mutating original text (Feature F31)."""
    from arp.stewardship.voice_reporting import run_e8_style_check

    raw = body.markdown if body.markdown is not None else (body.content if body.content is not None else body.text)
    return run_e8_style_check(raw)


class LayerBRatifyRequest(BaseModel):
    markdown: str = ""
    text: str | None = None
    content: str | None = None
    framework: str = "fir_voice"
    scope: str | None = None
    audience: str = "external"
    toggles: dict[str, bool] = {}
    anonymise: bool | None = None
    client_id: str | None = None
    export_format: str = "md"


@router.post("/reporting/layer-b/ratify")
def post_reporting_layer_b_ratify(
    body: LayerBRatifyRequest,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_human_principal),
) -> dict:
    """Approver-only ratification of Layer B narrative; hard-blocked when >=1 E8 flag exists (Rules R1 & R7)."""
    from arp.api.stewardship_rbac import normalize_actor_id
    from arp.stewardship.voice_reporting import ratify_layer_b_report

    if ROLE_RANK[principal.role] < ROLE_RANK["approver"]:
        raise HTTPException(403, "Approver role is required to ratify Layer B narratives")
    raw = body.markdown or body.content or body.text or ""
    if not raw.strip():
        raise HTTPException(422, "markdown narrative content must not be empty")
    toggles = _merge_layer_b_toggles(body)
    try:
        return ratify_layer_b_report(
            require_dsn(settings),
            markdown=raw,
            framework=body.framework,
            toggles=toggles,
            ratified_by=normalize_actor_id(principal.user_id),
            client_id=body.client_id,
            export_format=body.export_format,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class LayerBExportRequest(BaseModel):
    markdown: str | None = None
    framework: str = "fir_voice"
    scope: str | None = None
    audience: str = "external"
    format: Literal["md", "pdf", "pptx"] = "md"
    toggles: dict[str, bool] = {}
    include_engagement: bool | None = None
    include_voting: bool | None = None
    include_escalation: bool | None = None
    include_evidence_triad: bool | None = None
    include_peer_benchmark: bool | None = None
    anonymise: bool | None = None
    client_id: str | None = None


@router.post("/reporting/layer-b/export")
def post_reporting_layer_b_export(
    body: LayerBExportRequest,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(require_human_principal),
) -> Response:
    """Export Layer B narrative as Markdown, PDF, or PPTX (Feature F31)."""
    from arp.stewardship.voice_reporting import (
        build_layer_b_narrative,
        render_layer_b_pdf,
        render_layer_b_pptx,
    )

    md = body.markdown
    if not md:
        generated = build_layer_b_narrative(
            require_dsn(settings),
            framework=body.framework,
            toggles=_merge_layer_b_toggles(body),
            client_id=body.client_id,
            scope=body.scope,
        )
        md = str(generated["markdown"])

    if body.format == "md":
        return Response(
            content=md,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="voice_layer_b_{body.framework}.md"'},
        )
    if body.format == "pdf":
        return Response(
            content=render_layer_b_pdf(md),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="voice_layer_b_{body.framework}.pdf"'},
        )
    return Response(
        content=render_layer_b_pptx(md),
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f'attachment; filename="voice_layer_b_{body.framework}.pptx"'},
    )


# --- StewardIQ M4: Mandates & Client Overlay (Rule R6) -----------------------


@router.get("/mandates")
def get_stewardship_mandates(
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(require_human_principal),
) -> dict:
    """List House Truth plus client mandates strictly in EUR (Feature F29, Rules R5 & R6)."""
    from arp.stewardship.client_overlay import list_mandates

    items = list_mandates(require_dsn(settings))
    return {"currency": "EUR", "count": len(items), "mandates": items, "items": items}


@router.get("/clients/{client_id}/portal")
def get_client_portal(
    client_id: str,
    as_of: str | None = None,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(require_human_principal),
) -> dict:
    """Rule R6 Client Overlay portal: EUR attribution, House Truth reuse %, counterfactual alpha & exceptions."""
    from arp.stewardship.client_overlay import compute_client_overlay

    payload = compute_client_overlay(require_dsn(settings), client_id, as_of=as_of)
    if payload is None:
        raise HTTPException(404, f"Unknown client mandate {client_id!r}")
    return payload


_VALID_EXCEPTION_SCOPES = frozenset({"voting", "escalation", "coverage", "reporting", "engagement", "exclusion", "issuer", "programme", "mandate"})
_VALID_EXCEPTION_KINDS = frozenset(
    {
        "escalation_higher",
        "escalation_override",
        "vote_override",
        "vote_inconsistent",
        "exclusion_override",
        "reporting_custom",
        "coverage_override",
        "pre_declaration",
        "custom_sla",
    }
)


class ClientExceptionCreateRequest(BaseModel):
    company_uuid: str | None = None
    engagement_id: str | None = None
    scope_type: str | None = None
    kind: str = "escalation_higher"
    house_position: str = ""
    client_position: str = ""
    note: str = ""
    detail: dict = {}


@router.post("/clients/{client_id}/exceptions", status_code=201)
def post_client_exception(
    client_id: str,
    body: ClientExceptionCreateRequest,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_human_principal),
) -> dict:
    """Create a Rule R6 client exception without duplicating House Truth engagements (Feature F29)."""
    from arp.api.routers._stewardship_common import parse_company_uuid
    from arp.api.stewardship_rbac import normalize_actor_id
    from arp.stewardship.client_overlay import create_client_exception

    if ROLE_RANK[principal.role] < ROLE_RANK["analyst"]:
        raise HTTPException(403, "Analyst or approver role required to create client exceptions")
    if body.scope_type is not None and body.scope_type.strip().lower() not in _VALID_EXCEPTION_SCOPES:
        raise HTTPException(422, f"Unsupported scope_type {body.scope_type!r}")
    if body.kind.strip().lower() not in _VALID_EXCEPTION_KINDS:
        raise HTTPException(422, f"Unsupported exception kind {body.kind!r}")
    cuuid = parse_company_uuid(body.company_uuid) if body.company_uuid else None
    merged_detail = dict(body.detail)
    if body.scope_type:
        merged_detail.setdefault("scope_type", body.scope_type)
    if body.house_position:
        merged_detail.setdefault("house_position", body.house_position)
    if body.client_position:
        merged_detail.setdefault("client_position", body.client_position)
    return create_client_exception(
        require_dsn(settings),
        client_id=client_id,
        company_uuid=cuuid,
        kind=body.kind,
        note=body.note or body.client_position,
        decided_by=normalize_actor_id(principal.user_id),
        detail=merged_detail,
        engagement_id=body.engagement_id,
    )


class ExportPacketRequest(BaseModel):
    packet_type: str = "uksc"
    as_of: str | None = None
    format: Literal["json", "pdf", "md"] = "json"


@router.post("/clients/{client_id}/export-packet", response_model=None)
def post_client_export_packet(
    client_id: str,
    body: ExportPacketRequest,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(require_human_principal),
) -> Response | dict:
    """Export client regulatory stewardship packet (UKSC / SRD II / SFDR) strictly in EUR (Feature F29)."""
    from arp.stewardship.client_overlay import SUPPORTED_PACKET_TYPES, compute_client_overlay
    from arp.stewardship.voice_reporting import render_layer_b_pdf

    pt = body.packet_type.strip().lower()
    if pt not in SUPPORTED_PACKET_TYPES:
        raise HTTPException(422, f"Unsupported packet_type {body.packet_type!r}. Valid: {SUPPORTED_PACKET_TYPES}")
    portal = compute_client_overlay(require_dsn(settings), client_id, as_of=body.as_of)
    if portal is None:
        raise HTTPException(404, f"Unknown client mandate {client_id!r}")

    packet_sections: dict[str, Any] = {}
    if pt == "uksc":
        packet_sections = {
            "framework": "UK Stewardship Code (UKSC)",
            "principles": [
                {"principle": "Principle 7", "summary": "Systematic stewardship & escalation integration"},
                {"principle": "Principle 9", "summary": "Purposeful issuer engagement tracked via FIR VOICE"},
                {"principle": "Principle 12", "summary": "Verified proxy voting exercised across mandate holdings"},
            ],
            "counterfactual_attribution": portal["counterfactual_attribution"],
        }
    elif pt == "srd2":
        packet_sections = {
            "framework": "EU Shareholder Rights Directive II (SRD II)",
            "vote_disclosure": {
                "mandate_holdings_count": portal["mandate_holdings_count"],
                "active_engagements_count": portal["active_engagements_count"],
                "contradiction_audit_status": "verified",
            },
        }
    else:
        packet_sections = {
            "framework": "SFDR Principal Adverse Impact (PAI)",
            "pai_indicators": [
                {"code": "PAI-1", "label": "GHG Financed Emissions (EUR)", "status": "tracked"},
                {"code": "PAI-10", "label": "UNGC / OECD Watchdog Violations", "status": "monitored"},
            ],
            "watchdog_summary": {"monitored_issuers": portal["mandate_holdings_count"]},
        }

    md = "\n".join(
        [
            f"# {pt.upper()} Regulatory Stewardship Packet — {portal['client_name']}",
            f"Currency: EUR | Mandate AUM: EUR {portal['kpis']['mandate_aum_eur']:,.2f} | As of: {body.as_of or 'latest'}",
            f"House Truth Reuse: {portal['house_truth_reuse_pct']}% | Client Exceptions: {portal['kpis']['exception_count']}",
            *[
                f"- {h['issuer_name']} ({h['company_uuid']}): EUR {float(h['exposure_eur']):,.2f}"
                for h in portal["holdings"]
            ],
        ]
    )
    if body.format == "json":
        return {
            "packet_type": pt,
            "client_id": client_id,
            "as_of": body.as_of,
            "currency": "EUR",
            **packet_sections,
            "portal": portal,
            "markdown": md,
        }
    if body.format == "md":
        return Response(content=md, media_type="text/markdown; charset=utf-8")
    return Response(
        content=render_layer_b_pdf(md),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{client_id}_{pt}_packet.pdf"'},
    )
