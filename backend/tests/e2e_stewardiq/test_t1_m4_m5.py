"""StewardIQ E2E Tier 1 — Feature Coverage for M4 (Overlay & Reporting) & M5 (Hardening).

Covers Features F29-F34 with 5 happy-path tests per feature (30 tests total):
- F29: Client Overlay Portal, R6 Zero Duplication, as_of divestment, UKSC/SRD II/SFDR packets, Mandates
- F30: FIR VOICE Layer A External (52 cols) / Internal Audit (53 cols), Zero-Leakage masking, anti-Cartesian CTE, KPIs/PDF
- F31: FIR VOICE Layer B 4 frameworks, 6 toggles, E8 Style Check, Approver ratify -> stw_report_runs, MD/PDF/PPTX export
- F32: Standalone `arp worker run` (7 schedulers + plan_worker), API lifespan isolation, safe heartbeat turn reaping, SIGTERM
- F33: Enterprise OIDC Auth (`ARP_AUTH_MODE=oidc`), JWT role/grant mapping, Four-Eyes, JWKS `kid` rotation
- F34: Hot-path `# shortcut:` fixes (`waiting.py`, `argus/documents.py`, `review/decide.py`), empty `legacy_companies` reads
"""

from __future__ import annotations

import base64
import csv
import io
import json
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from sqlalchemy import text

from tests.e2e_stewardiq._helpers import (
    CANONICAL_LAYER_A_EXTERNAL_COLS,
    CANONICAL_LAYER_A_INTERNAL_COLS,
    assert_no_non_eur_currency,
    assert_zero_l3_leakage,
    ensure_stewardiq_programmes,
    has_table,
    resolve_col,
    seed_activity,
    seed_company,
    seed_document,
    seed_engagement,
    seed_evidence_assessment,
    seed_field_observation,
    seed_holding,
    seed_objective,
    seed_objective_library_item,
    seed_vote_chain,
    table_columns,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier1]

SEVEN_SCHEDULERS: tuple[str, ...] = (
    "scheduler",
    "taxonomy_researcher_scheduler",
    "calibration_scheduler",
    "emerging_themes_scheduler",
    "portfolio_monitoring_scheduler",
    "publishing_scheduler",
    "review_analytics_scheduler",
)


# ---------------------------------------------------------------------------
# Local Opaque-Box Helpers (JWT/JWKS, DB Seeding, API Response Parsing)
# ---------------------------------------------------------------------------


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _int_to_b64url(value: int) -> str:
    length = (value.bit_length() + 7) // 8
    return _b64url(value.to_bytes(length, "big"))


def _generate_rsa_keypair() -> tuple[Any, dict[str, Any]]:
    from cryptography.hazmat.primitives.asymmetric import rsa

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_nums = private_key.public_key().public_numbers()
    jwk = {
        "kty": "RSA",
        "use": "sig",
        "alg": "RS256",
        "n": _int_to_b64url(pub_nums.n),
        "e": _int_to_b64url(pub_nums.e),
    }
    return private_key, jwk


def _sign_rs256_jwt(private_key: Any, *, kid: str, claims: dict[str, Any]) -> str:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    header = {"alg": "RS256", "typ": "JWT", "kid": kid}
    signing_input = f"{_b64url(json.dumps(header).encode())}.{_b64url(json.dumps(claims).encode())}"
    sig = private_key.sign(signing_input.encode("ascii"), padding.PKCS1v15(), hashes.SHA256())
    return f"{signing_input}.{_b64url(sig)}"


class _LocalJWKSServer:
    """Ephemeral localhost JWKS server supporting live `kid` rotation."""

    def __init__(self) -> None:
        self.keys: dict[str, tuple[Any, dict[str, Any]]] = {}
        self._lock = threading.Lock()
        self.issuer = ""
        self.jwks_uri = ""
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def add_key(self, kid: str) -> Any:
        priv, jwk = _generate_rsa_keypair()
        jwk["kid"] = kid
        with self._lock:
            self.keys[kid] = (priv, jwk)
        return priv

    def sign(self, kid: str, claims: dict[str, Any]) -> str:
        with self._lock:
            priv, _ = self.keys[kid]
        return _sign_rs256_jwt(priv, kid=kid, claims=claims)

    def jwks_payload(self) -> dict[str, Any]:
        with self._lock:
            return {"keys": [dict(jwk) for _, jwk in self.keys.values()]}

    def start(self) -> None:
        server_ref = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                if self.path.endswith("/jwks.json"):
                    body = json.dumps(server_ref.jwks_payload()).encode("utf-8")
                elif self.path.endswith("/.well-known/openid-configuration"):
                    body = json.dumps(
                        {"issuer": server_ref.issuer, "jwks_uri": server_ref.jwks_uri}
                    ).encode("utf-8")
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = self._httpd.server_address[1]
        self.issuer = f"http://127.0.0.1:{port}"
        self.jwks_uri = f"{self.issuer}/.well-known/jwks.json"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2)


@contextmanager
def _oidc_jwks_env(monkeypatch: pytest.MonkeyPatch, audience: str = "stewardiq-api"):
    """Spin up an ephemeral JWKS server and configure `ARP_AUTH_MODE=oidc`."""
    from arp.config import get_settings

    srv = _LocalJWKSServer()
    srv.add_key("kid-1")
    srv.start()
    monkeypatch.setenv("ARP_AUTH_MODE", "oidc")
    monkeypatch.setenv("ARP_OIDC_ISSUER", srv.issuer)
    monkeypatch.setenv("ARP_OIDC_AUDIENCE", audience)
    monkeypatch.setenv("ARP_OIDC_JWKS_URI", srv.jwks_uri)
    get_settings.cache_clear()
    try:
        yield srv
    finally:
        srv.stop()
        get_settings.cache_clear()


def _oidc_claims(
    issuer: str,
    *,
    sub: str,
    role: str,
    roles: list[str] | None = None,
    audience: str = "stewardiq-api",
    exp_delta_s: int = 3600,
) -> dict[str, Any]:
    now = int(time.time())
    return {
        "iss": issuer,
        "aud": audience,
        "sub": sub,
        "email": sub,
        "name": sub,
        "role": role,
        "roles": roles if roles is not None else ["snapshot_reader", "holdings_reader"],
        "iat": now - 5,
        "nbf": now - 5,
        "exp": now + exp_delta_s,
    }


def _seed_client_exception(
    conn: Any,
    *,
    client_id: str,
    company_uuid: uuid.UUID,
    kind: str = "escalation_higher",
    scope_type: str = "escalation",
    house_position: str = "Step 2 at 60d SLA",
    client_position: str = "Step 2 at 30d SLA",
    status: str = "open",
) -> str:
    """Insert a `stw_client_exceptions` row adapting cleanly to canonical columns."""
    assert has_table(conn, "stw_client_exceptions"), "Missing table 'stw_client_exceptions'"
    cols = table_columns(conn, "stw_client_exceptions")
    exc_id = f"exc_{uuid.uuid4().hex[:10]}"
    pk_col = resolve_col(conn, "stw_client_exceptions", "exception_id", "id")
    values: dict[str, Any] = {
        pk_col: exc_id,
        "client_id": client_id,
        "company_uuid": company_uuid,
        "company_id": str(company_uuid),
        "domain": scope_type,
        "scope_type": scope_type,
        "subject_id": str(company_uuid),
        "kind": kind,
        "house_position": house_position,
        "client_position": client_position,
        "rule_expression": "sla_days <= 30",
        "rationale": "Client mandate tighter SLA",
        "detail": json.dumps({"house": house_position, "client": client_position}),
        "status": status,
        "decided_by": "analyst_1",
    }
    col_names = [c for c in values if c in cols]
    col_sql = ", ".join(col_names)
    val_sql = ", ".join(f"CAST(:{c} AS jsonb)" if c == "detail" else f":{c}" for c in col_names)
    conn.execute(text(f"INSERT INTO stw_client_exceptions ({col_sql}) VALUES ({val_sql})"), values)
    return exc_id


def _seed_voice_reporting_fixture(conn: Any) -> dict[str, Any]:
    """Seed Engagement (L4 approved, L3 approved, L2, L4 pending) + Routine Dialogue."""
    ensure_stewardiq_programmes(conn)
    seed_objective_library_item(conn, "CLIM-STRAT-01", default_ambition="Strategic")
    seed_objective_library_item(conn, "CLIM-OPER-01", default_ambition="Operational")

    rwe_id = seed_company(
        conn, name="RWE AG", country="DE", sector="Utilities",
        lei="529900GB7KCA94ACC940", isin="DE0007037129",
    )
    doc_id = seed_document(conn, rwe_id, title="RWE FY25 Integrated Report")
    eng_id = seed_engagement(conn, rwe_id, coverage_tier="bilateral", current_escalation_step=2)

    obj_l4_app = seed_objective(
        conn, eng_id, library_code="CLIM-STRAT-01", ambition_level="Strategic",
        objective_description="2030 coal phaseout capex alignment",
    )
    seed_evidence_assessment(
        conn, eng_id, obj_l4_app, assessed_by="analyst_1", influence_level=4,
        external_confounders="EU ETS carbon price movement and German grid regulation.",
        influence_rationale="Validated L4 transition capex reallocation confirmed by CFO.",
        validation_status="Approved", validator_name="approver_1",
        validation_date="2025-05-01T12:00:00+00:00", grounded_document_id=doc_id,
    )

    obj_l3_app = seed_objective(
        conn, eng_id, library_code="CLIM-OPER-01", ambition_level="Operational",
        objective_description="Scope 3 disclosure coverage",
    )
    seed_evidence_assessment(
        conn, eng_id, obj_l3_app, assessed_by="analyst_1", influence_level=3,
        external_confounders="CSRD ESRS E1 mandatory reporting timeline.",
        influence_rationale="Validated L3 Scope 3 category breakdown.",
        validation_status="Approved", validator_name="approver_1",
        validation_date="2025-05-02T12:00:00+00:00",
    )

    obj_l2 = seed_objective(
        conn, eng_id, library_code="CLIM-OPER-01", ambition_level="Transparency",
        objective_description="Quarterly capex reporting transparency",
    )
    seed_evidence_assessment(
        conn, eng_id, obj_l2, assessed_by="analyst_1", influence_level=2,
        external_confounders="", influence_rationale="L2 signal logged after IR call.",
        validation_status="Not Required",
    )

    obj_held = seed_objective(
        conn, eng_id, library_code="CLIM-STRAT-01", ambition_level="Strategic",
        objective_description="Brevik CCS capex commitment",
    )
    seed_evidence_assessment(
        conn, eng_id, obj_held, assessed_by="analyst_1", influence_level=4,
        external_confounders="EU Innovation Fund grant co-financing.",
        influence_rationale="Analyst proposes L4 for SECRET-HELD-L4-RATIONALE-MARKER milestone.",
        validation_status="Pending Review",
    )

    veloce_id = seed_company(
        conn, name="Veloce Cloud Systems SA", country="FR", sector="Technology",
        lei="549300VELOCE00000001", isin="FR001400VEL1",
    )
    dlg_eng_id = seed_engagement(
        conn, veloce_id, interaction_class="Dialogue", coverage_tier="monitor",
    )
    obj_dlg = seed_objective(
        conn, dlg_eng_id, library_code="CLIM-OPER-01", ambition_level="Transparency",
        objective_description="Routine energy efficiency check-in",
    )

    return {
        "rwe_id": rwe_id,
        "eng_id": eng_id,
        "doc_id": doc_id,
        "obj_l4_app": obj_l4_app,
        "obj_l3_app": obj_l3_app,
        "obj_l2": obj_l2,
        "obj_held": obj_held,
        "veloce_id": veloce_id,
        "dlg_eng_id": dlg_eng_id,
        "obj_dlg": obj_dlg,
    }


def _extract_rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return payload
    for key in ("rows", "items", "records", "data"):
        if isinstance(payload, dict) and isinstance(payload.get(key), list):
            return payload[key]
    raise AssertionError(f"Expected list of rows in payload, got keys: {list(payload) if isinstance(payload, dict) else type(payload)}")


def _insert_running_turn(
    conn: Any,
    *,
    table_name: str,
    worker_id: str | None,
    heartbeat_at: datetime,
    started_at: datetime | None = None,
) -> int:
    """Insert a synthetic `running` row into `refine_turns` or `desk_turns`."""
    cols = table_columns(conn, table_name)
    assert {"heartbeat_at", "worker_id"}.issubset(cols), (
        f"F32 requires 'heartbeat_at' and 'worker_id' columns on {table_name}; found {sorted(cols)}"
    )
    created = started_at or heartbeat_at
    if table_name == "refine_turns":
        vals: dict[str, Any] = {
            "kind": "rfp",
            "doc_id": f"doc_{uuid.uuid4().hex[:8]}",
            "user_id": "analyst_1",
            "message": "check turn",
            "status": "running",
            "created_at": created,
            "updated_at": heartbeat_at,
            "heartbeat_at": heartbeat_at,
            "worker_id": worker_id,
        }
    else:
        chat_id = f"chat_{uuid.uuid4().hex[:8]}"
        if has_table(conn, "desk_chats"):
            conn.execute(
                text(
                    "INSERT INTO desk_chats (chat_id, user_id, title) "
                    "VALUES (:cid, 'analyst_1', 'Test Chat') ON CONFLICT DO NOTHING"
                ),
                {"cid": chat_id},
            )
        vals = {
            "chat_id": chat_id,
            "user_id": "analyst_1",
            "question": "What is exposure?",
            "status": "running",
            "created_at": created,
            "updated_at": heartbeat_at,
            "heartbeat_at": heartbeat_at,
            "worker_id": worker_id,
        }
    col_names = [c for c in vals if c in cols]
    col_sql = ", ".join(col_names)
    param_sql = ", ".join(f":{c}" for c in col_names)
    row_id = conn.execute(
        text(f"INSERT INTO {table_name} ({col_sql}) VALUES ({param_sql}) RETURNING id"),
        vals,
    ).scalar_one()
    return int(row_id)


def _seed_barrier_bulk_run(run_store: Any, n_items: int) -> tuple[str, list[dict[str, str]]]:
    """Create a barrier derivation run with `n_items` pending `unchanged` cells."""
    from arp.review.context import build_context
    from arp.schemas.common import JobStatus
    from arp.schemas.review import ReviewItem, ReviewItemKind
    from arp.storage.run_store import RunManifest
    from arp.transition_barrier import RUN_TYPE as BARRIER_RUN_TYPE
    from arp.transition_barrier.ratings import Ratings

    run_id = f"tb_bulk_{uuid.uuid4().hex[:8]}"
    run_store.create_run(RunManifest(run_id=run_id, run_type=BARRIER_RUN_TYPE, status=JobStatus.COMPLETED))
    ratings = Ratings(run_store)
    cells = list(ratings.all_cells())[:n_items]
    assert len(cells) == n_items, f"Need at least {n_items} barrier cells for bulk-approve test"

    queue_items: list[dict[str, Any]] = []
    results_rows: list[dict[str, Any]] = []
    for cell in cells:
        key = f"{cell.code}:{cell.region}"
        current_rating = cell.rating.value
        queue_items.append(
            ReviewItem(
                run_id=run_id,
                run_type=BARRIER_RUN_TYPE,
                item_key=key,
                kind=ReviewItemKind.BARRIER_CELL,
                summary=f"Unchanged rating {current_rating} for {key}",
                payload={
                    "kind": "unchanged",
                    "code": cell.code,
                    "region": cell.region,
                    "current": current_rating,
                    "proposed": current_rating,
                    "entered_by": ["analyst_2"],
                },
            ).model_dump(mode="json")
        )
        results_rows.append(
            {
                "_key": key,
                "code": cell.code,
                "region": cell.region,
                "rating": current_rating,
                "confidence": "medium",
                "summary": "No rating change",
                "evidence": [],
            }
        )
    run_store.write_review_queue(run_id, queue_items)
    run_store.write_results(run_id, results_rows)

    from arp.api.auth import Principal
    from arp.config import get_settings

    principal = Principal(user_id="approver_1", name="Approver One", role="approver", roles=[])
    settings = get_settings()
    bulk_items: list[dict[str, str]] = []
    for row in queue_items:
        ctx = build_context(run_store, run_id, row["item_key"], principal, settings=settings, content_store=None)
        bulk_items.append({"item_key": row["item_key"], "context_etag": ctx["etag"]})
    return run_id, bulk_items


# ===========================================================================
# F29 — Workspace 6: Client Overlay & Global Mandate Switcher (5 Tier 1 tests)
# ===========================================================================


def test_t1_f29_01_client_portal_kpis_and_counterfactual_attribution_eur(api_client, db_engine):
    """T1-F29-01: Client portal returns holdings-derived KPIs + counterfactual alpha_pp strictly in EUR."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        engaged_cid = seed_company(conn, name="RWE AG", country="DE", sector="Utilities", isin="DE0007037129")
        control_cid = seed_company(conn, name="Peer Utility Control SA", country="FR", sector="Utilities", isin="FR0000129999")
        seed_holding(
            conn, engaged_cid, portfolio_id="nordic", security_id="sec_rwe_n",
            isin="DE0007037129", asset_class="equity", market_value_eur=145_000_000.0, as_of_date="2026-04-15",
        )
        seed_holding(
            conn, control_cid, portfolio_id="nordic", security_id="sec_peer_n",
            isin="FR0000129999", asset_class="equity", market_value_eur=80_000_000.0, as_of_date="2026-04-15",
        )
        seed_engagement(conn, engaged_cid, coverage_tier="bilateral", current_escalation_step=2)
        _seed_client_exception(conn, client_id="nordic", company_uuid=engaged_cid)

    resp = api_client("analyst").get("/api/stewardship/clients/nordic/portal", params={"as_of": "2026-04-15"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert_no_non_eur_currency(body)
    assert body["mandate_holdings_count"] >= 2
    assert body["active_engagements_count"] >= 1
    assert 0.0 <= float(body["house_truth_reuse_pct"]) <= 100.0
    assert len(body.get("overlay_exceptions", [])) >= 1

    counterfactual = body.get("counterfactual_attribution") or body.get("counterfactual")
    assert counterfactual, f"Missing counterfactual outcome attribution in portal payload: {list(body)}"
    metrics = counterfactual if isinstance(counterfactual, list) else counterfactual.get("metrics", [counterfactual])
    assert len(metrics) >= 1
    for m in metrics:
        engaged_pct = float(m["engaged_pct"])
        control_pct = float(m["control_pct"])
        assert float(m["alpha_pp"]) == pytest.approx(engaged_pct - control_pct, abs=1e-4)


def test_t1_f29_02_r6_zero_duplication_on_client_exception(api_client, db_engine):
    """T1-F29-02: Creating a client exception leaves COUNT(stw_engagements) strictly unchanged (R6)."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        rwe_id = seed_company(conn, name="RWE AG", country="DE", sector="Utilities", isin="DE0007037129")
        seed_holding(
            conn, rwe_id, portfolio_id="nordic", security_id="sec_rwe_r6",
            isin="DE0007037129", asset_class="equity", market_value_eur=150_000_000.0, as_of_date="2026-04-15",
        )
        seed_engagement(conn, rwe_id, coverage_tier="bilateral")
        before_eng = conn.execute(
            text("SELECT COUNT(*) FROM stw_engagements WHERE company_uuid = :cid"),
            {"cid": rwe_id},
        ).scalar_one()

    resp = api_client("analyst").post(
        "/api/stewardship/clients/nordic/exceptions",
        json={
            "company_uuid": str(rwe_id),
            "scope_type": "escalation",
            "kind": "escalation_higher",
            "house_position": "60d SLA trigger",
            "client_position": "30d SLA trigger for Nordic Sovereign",
            "rule_expression": "sla_days <= 30",
            "rationale": "Nordic mandate strict climate SLA",
        },
    )
    assert resp.status_code in (200, 201), resp.text

    with db_engine.connect() as conn:
        after_eng = conn.execute(
            text("SELECT COUNT(*) FROM stw_engagements WHERE company_uuid = :cid"),
            {"cid": rwe_id},
        ).scalar_one()
        exc_count = conn.execute(
            text("SELECT COUNT(*) FROM stw_client_exceptions WHERE client_id = 'nordic'"),
        ).scalar_one()

    assert before_eng == 1
    assert after_eng == 1, f"R6 violation: stw_engagements duplicated ({before_eng} -> {after_eng})"
    assert exc_count >= 1


def test_t1_f29_03_as_of_divestment_attribution_across_two_dates(api_client, db_engine):
    """T1-F29-03: Client attribution honors holdings.as_of_date across divestment while House Truth persists."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid_divested = seed_company(conn, name="Divested Coal Corp", country="DE", sector="Utilities", isin="DE000DIV0001")
        cid_retained = seed_company(conn, name="Retained Grid AG", country="DE", sector="Utilities", isin="DE000RET0001")
        seed_engagement(conn, cid_divested, coverage_tier="bilateral")
        seed_engagement(conn, cid_retained, coverage_tier="bilateral")
        # Both held on 2025-12-31
        seed_holding(
            conn, cid_divested, portfolio_id="ukdb", security_id="sec_div_1",
            isin="DE000DIV0001", asset_class="equity", market_value_eur=90_000_000.0, as_of_date="2025-12-31",
        )
        seed_holding(
            conn, cid_retained, portfolio_id="ukdb", security_id="sec_ret_1",
            isin="DE000RET0001", asset_class="equity", market_value_eur=110_000_000.0, as_of_date="2025-12-31",
        )
        # Only Retained Grid AG held on 2026-03-31
        seed_holding(
            conn, cid_retained, portfolio_id="ukdb", security_id="sec_ret_1",
            isin="DE000RET0001", asset_class="equity", market_value_eur=115_000_000.0, as_of_date="2026-03-31",
        )

    client = api_client("analyst")
    r_before = client.get("/api/stewardship/clients/ukdb/portal", params={"as_of": "2025-12-31"})
    r_after = client.get("/api/stewardship/clients/ukdb/portal", params={"as_of": "2026-03-31"})
    assert r_before.status_code == 200, r_before.text
    assert r_after.status_code == 200, r_after.text
    assert r_before.json()["active_engagements_count"] == 2
    assert r_after.json()["active_engagements_count"] == 1
    assert "Divested Coal Corp" not in json.dumps(r_after.json())

    with db_engine.connect() as conn:
        house_still_exists = conn.execute(
            text("SELECT COUNT(*) FROM stw_engagements WHERE company_uuid = :cid"),
            {"cid": cid_divested},
        ).scalar_one()
    assert house_still_exists == 1, "House Truth engagement must remain untouched after client divestment"


def test_t1_f29_04_export_regulatory_packets_uksc_srd2_sfdr(api_client, db_engine):
    """T1-F29-04: export-packet compiles deterministic UKSC, SRD II, and SFDR packets in EUR."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="TotalEnergies SE", country="FR", sector="Oil & Gas", isin="FR0000120271")
        seed_holding(
            conn, cid, portfolio_id="ukdb", security_id="sec_tte_ukdb",
            isin="FR0000120271", asset_class="equity", market_value_eur=140_000_000.0, as_of_date="2026-04-15",
        )
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral", current_escalation_step=2)
        obj_id = seed_objective(conn, eng_id, library_code=None, ambition_level="Strategic")
        item_id = seed_vote_chain(
            conn, cid, meeting_id="mtg_tte_p1", item_id="item_tte_p1",
            decision_id="dec_tte_p1", vote="AGAINST", against_management=True,
        )
        item_col = resolve_col(conn, "stw_objective_vote_links", "vote_item_id", "resolution_id")
        conn.execute(
            text(
                f"INSERT INTO stw_objective_vote_links (objective_id, {item_col}, link_type) "
                "VALUES (:oid, :vid, 'escalation_lever')"
            ),
            {"oid": obj_id, "vid": item_id},
        )

    client = api_client("analyst")
    for packet_type in ("uksc", "srd2", "sfdr"):
        resp = client.post(
            "/api/stewardship/clients/ukdb/export-packet",
            json={"packet_type": packet_type, "as_of": "2026-04-15"},
        )
        assert resp.status_code == 200, f"{packet_type} failed: {resp.text}"
        body = resp.json()
        assert_no_non_eur_currency(body)
        serialized = json.dumps(body).lower()
        if packet_type == "uksc":
            assert any(k in serialized for k in ("principle", "counterfactual", "uksc"))
        elif packet_type == "srd2":
            assert any(k in serialized for k in ("vote", "contradiction", "srd"))
        else:
            assert any(k in serialized for k in ("pai", "sfdr", "watchdog"))


def test_t1_f29_05_list_mandates_house_truth_and_clients_eur(api_client, db_engine):
    """T1-F29-05: GET /api/stewardship/mandates lists House Truth plus client mandates strictly in EUR."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="Siemens Energy AG", country="DE", sector="Industrials", isin="DE000ENER6Y0")
        seed_holding(
            conn, cid, portfolio_id="nordic", security_id="sec_sie_n",
            isin="DE000ENER6Y0", asset_class="equity", market_value_eur=120_000_000.0, as_of_date="2026-04-15",
        )
        seed_holding(
            conn, cid, portfolio_id="ukdb", security_id="sec_sie_u",
            isin="DE000ENER6Y0", asset_class="equity", market_value_eur=65_000_000.0, as_of_date="2026-04-15",
        )

    resp = api_client("viewer").get("/api/stewardship/mandates")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert_no_non_eur_currency(body)
    mandates = body if isinstance(body, list) else body.get("mandates", body.get("items", []))
    ids = {m.get("mandate_id") or m.get("id") or m.get("client_id") for m in mandates}
    assert "house" in ids, f"Expected 'house' mandate in {ids}"
    assert len(ids) >= 2


# ===========================================================================
# F30 — Workspace 7A: Stewardship Reporting Layer A (5 Tier 1 tests)
# ===========================================================================


def test_t1_f30_01_layer_a_external_52_cols_dialogue_excluded_and_categories(api_client, db_engine):
    """T1-F30-01: External Layer A JSON & CSV expose exact 52 cols, 0 Dialogues, exact derived categories."""
    with db_engine.begin() as conn:
        fx = _seed_voice_reporting_fixture(conn)

    client = api_client("viewer")
    r_json = client.get("/api/stewardship/reporting/layer-a", params={"audience": "external"})
    assert r_json.status_code == 200, r_json.text
    rows = _extract_rows(r_json.json())
    by_obj = {r["objective_id"]: r for r in rows}

    assert fx["obj_dlg"] not in by_obj, "Routine Dialogue MUST be excluded from external Layer A"
    assert by_obj[fx["obj_l4_app"]]["derived_voice_category"] == "Transformation"
    assert by_obj[fx["obj_l3_app"]]["derived_voice_category"] == "Contributory"
    assert by_obj[fx["obj_l2"]]["derived_voice_category"] == "Signal"

    r_csv = client.get("/api/stewardship/reporting/layer-a.csv", params={"audience": "external"})
    assert r_csv.status_code == 200, r_csv.text
    reader = list(csv.reader(io.StringIO(r_csv.text)))
    assert len(reader) >= 2
    header = reader[0]
    assert len(header) == 52, f"Expected exact 52 external columns, got {len(header)}: {header}"
    assert "proposed_influence_level" not in header
    assert set(header) - {"company_uuid"} == set(CANONICAL_LAYER_A_EXTERNAL_COLS) - {"company_id"} or tuple(header) == CANONICAL_LAYER_A_EXTERNAL_COLS
    assert "Veloce Cloud Systems SA" not in r_csv.text


def test_t1_f30_02_layer_a_internal_audit_53_cols_unmasked_and_dialogues(api_client, db_engine):
    """T1-F30-02: Internal Audit Layer A exposes exact 53 cols, proposed_influence_level, unmasked rationale & Dialogues."""
    with db_engine.begin() as conn:
        fx = _seed_voice_reporting_fixture(conn)

    client = api_client("analyst")
    r_json = client.get("/api/stewardship/reporting/layer-a", params={"audience": "internal_audit"})
    assert r_json.status_code == 200, r_json.text
    rows = _extract_rows(r_json.json())
    by_obj = {r["objective_id"]: r for r in rows}

    assert fx["obj_dlg"] in by_obj, "Internal audit view MUST include Routine Dialogues"
    assert by_obj[fx["obj_dlg"]]["derived_voice_category"] == "N/A (Dialogue)"
    held_row = by_obj[fx["obj_held"]]
    assert held_row["proposed_influence_level"] == 4
    assert "SECRET-HELD-L4-RATIONALE-MARKER" in str(held_row["influence_rationale"])

    r_csv = client.get("/api/stewardship/reporting/layer-a.csv", params={"audience": "internal_audit"})
    assert r_csv.status_code == 200, r_csv.text
    header = next(csv.reader(io.StringIO(r_csv.text)))
    assert len(header) == 53, f"Expected exact 53 internal audit columns, got {len(header)}"
    assert "proposed_influence_level" in header
    assert len(CANONICAL_LAYER_A_INTERNAL_COLS) == 53


def test_t1_f30_03_held_l3_plus_zero_leakage_masking_json_and_csv(api_client, db_engine):
    """T1-F30-03: Held L3+ (Pending Review) is completely masked across JSON & CSV including rationale & formula."""
    with db_engine.begin() as conn:
        fx = _seed_voice_reporting_fixture(conn)

    client = api_client("viewer")
    r_json = client.get("/api/stewardship/reporting/layer-a", params={"audience": "external"})
    assert r_json.status_code == 200, r_json.text
    rows = _extract_rows(r_json.json())
    held_row = next(r for r in rows if r["objective_id"] == fx["obj_held"])
    assert_zero_l3_leakage(held_row, proposed_level=4, raw_rationale_marker="SECRET-HELD-L4-RATIONALE-MARKER")

    r_csv = client.get("/api/stewardship/reporting/layer-a.csv", params={"audience": "external"})
    assert r_csv.status_code == 200, r_csv.text
    dict_rows = list(csv.DictReader(io.StringIO(r_csv.text)))
    csv_held = next(r for r in dict_rows if r["objective_id"] == fx["obj_held"])
    assert csv_held["reportable_influence_level"] in ("", None)
    assert csv_held["influence_rationale"] == "Held pending four-eyes validation"
    assert "SECRET-HELD-L4-RATIONALE-MARKER" not in r_csv.text


def test_t1_f30_04_anti_cartesian_cte_exact_counts(api_client, db_engine):
    """T1-F30-04: 5 activities x 3 evidence assessments x 2 N-PX votes produce 1 row with exact counts."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Heidelberg Materials AG", country="DE", sector="Materials", isin="DE0006047004")
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral")
        obj_id = seed_objective(conn, eng_id, ambition_level="Strategic")

        for _idx in range(3):
            seed_activity(conn, eng_id, objective_id=obj_id, e6_interaction_type="informational", workflow_status="logged")
        for _idx in range(2):
            seed_activity(
                conn, eng_id, objective_id=obj_id, e6_interaction_type="advocacy_pressure",
                workflow_status="approved", approved_by="approver_1",
            )
        for day, lvl in (("2025-02-01", 1), ("2025-03-01", 2), ("2025-04-01", 2)):
            last_ev = seed_evidence_assessment(
                conn, eng_id, obj_id, assessment_date=day, influence_level=lvl, validation_status="Not Required",
            )
        item_1 = seed_vote_chain(
            conn, cid, meeting_id="mtg_hm_1", item_id="item_hm_1", decision_id="dec_hm_1",
            vote="AGAINST", against_management=True, sec_npx_accession="0001438934-25-002318",
        )
        item_2 = seed_vote_chain(
            conn, cid, meeting_id="mtg_hm_1", item_id="item_hm_2", decision_id="dec_hm_2",
            vote="FOR", against_management=False, sec_npx_accession="0001438934-25-002318",
        )
        item_col = resolve_col(conn, "stw_objective_vote_links", "vote_item_id", "resolution_id")
        for vid in (item_1, item_2):
            conn.execute(
                text(
                    f"INSERT INTO stw_objective_vote_links (objective_id, {item_col}, link_type) "
                    "VALUES (:oid, :vid, 'alignment_check')"
                ),
                {"oid": obj_id, "vid": vid},
            )

    resp = api_client("viewer").get("/api/stewardship/reporting/layer-a", params={"audience": "external"})
    assert resp.status_code == 200, resp.text
    matches = [r for r in _extract_rows(resp.json()) if r["objective_id"] == obj_id]
    assert len(matches) == 1, f"Cartesian fan-out detected: expected 1 row, got {len(matches)}"
    row = matches[0]
    assert int(row["total_activities"]) == 5
    assert int(row["advocacy_activities"]) == 2
    assert int(row["linked_votes_count"]) == 2
    assert int(row["votes_against_mgmt"]) == 1
    assert row["assessment_id"] == last_ev


def test_t1_f30_05_five_zero_llm_voice_kpis_and_layer_a_pdf(api_client, db_engine):
    """T1-F30-05: 5 zero-LLM VOICE KPIs compute accurately and layer-a.pdf emits valid PDF with zero leaked held scores."""
    with db_engine.begin() as conn:
        _seed_voice_reporting_fixture(conn)

    client = api_client("viewer")
    r_json = client.get("/api/stewardship/reporting/layer-a", params={"audience": "external"})
    assert r_json.status_code == 200, r_json.text
    body = r_json.json()
    kpis = body.get("kpis") or body.get("summary") or body
    assert int(kpis["voice_eligible_cases"]) >= 1
    assert int(kpis["excluded_dialogues_count"]) >= 1
    assert int(kpis["held_l3_plus_count"]) == 1
    assert int(kpis["derived_transformation_count"]) == 1
    # Approved reportable scores in fixture: L4 (4) + L3 (3) + L2 (2) -> mean = 3.0 (held L4 excluded!)
    assert float(kpis["mean_reportable_score"]) == pytest.approx(3.0, abs=1e-2)

    r_pdf = client.get("/api/stewardship/reporting/layer-a.pdf", params={"audience": "external"})
    assert r_pdf.status_code == 200, r_pdf.text
    assert r_pdf.content.startswith(b"%PDF"), "Expected valid %PDF binary header"
    assert b"SECRET-HELD-L4-RATIONALE-MARKER" not in r_pdf.content


# ===========================================================================
# F31 — Workspace 7B: Layer B Narrative & E8 Compliance Style Gate (5 tests)
# ===========================================================================


def test_t1_f31_01_layer_b_all_four_narrative_frameworks(api_client, db_engine):
    """T1-F31-01: Layer B generates structured briefs across all 4 narrative frameworks in EUR."""
    with db_engine.begin() as conn:
        fx = _seed_voice_reporting_fixture(conn)

    client = api_client("analyst")
    for framework in ("fir_voice", "case_study", "uksc_pdca", "client_brief"):
        resp = client.post(
            "/api/stewardship/reporting/layer-b",
            json={"framework": framework, "scope": str(fx["rwe_id"]), "audience": "external"},
        )
        assert resp.status_code == 200, f"framework={framework} failed: {resp.text}"
        body = resp.json()
        assert_no_non_eur_currency(body)
        assert body.get("framework") == framework
        sections = body.get("sections") or body.get("blocks")
        assert isinstance(sections, list) and len(sections) >= 3
        assert body.get("derived_voice_category") in ("Transformation", "Contributory", "Signal", "Pending Assessment")


def test_t1_f31_02_layer_b_six_optional_toggles_independently(api_client, db_engine):
    """T1-F31-02: All 6 optional Layer B history/privacy toggles operate independently."""
    with db_engine.begin() as conn:
        fx = _seed_voice_reporting_fixture(conn)
        seed_activity(conn, fx["eng_id"], objective_id=fx["obj_l4_app"], e6_interaction_type="informational")
        item_id = seed_vote_chain(
            conn, fx["rwe_id"], meeting_id="mtg_rwe_b", item_id="item_rwe_b",
            decision_id="dec_rwe_b", sec_npx_accession="0001021408-24-004974",
        )
        item_col = resolve_col(conn, "stw_objective_vote_links", "vote_item_id", "resolution_id")
        conn.execute(
            text(
                f"INSERT INTO stw_objective_vote_links (objective_id, {item_col}, link_type) "
                "VALUES (:oid, :vid, 'escalation_lever')"
            ),
            {"oid": fx["obj_l4_app"], "vid": item_id},
        )

    client = api_client("analyst")
    base_toggles = {
        "include_engagement": False,
        "include_voting": False,
        "include_escalation": False,
        "include_evidence_triad": False,
        "include_peer_benchmark": False,
        "anonymise": False,
    }
    base_resp = client.post(
        "/api/stewardship/reporting/layer-b",
        json={"framework": "fir_voice", "scope": str(fx["rwe_id"]), "audience": "external", **base_toggles},
    )
    assert base_resp.status_code == 200, base_resp.text
    base_text = json.dumps(base_resp.json())

    for toggle in base_toggles:
        toggled = {**base_toggles, toggle: True}
        resp = client.post(
            "/api/stewardship/reporting/layer-b",
            json={"framework": "fir_voice", "scope": str(fx["rwe_id"]), "audience": "external", **toggled},
        )
        assert resp.status_code == 200, f"toggle={toggle} failed: {resp.text}"
        text_out = json.dumps(resp.json())
        assert text_out != base_text, f"Toggle {toggle}=True had no observable effect on Layer B output"
        if toggle == "include_voting":
            assert "0001021408-24-004974" in text_out
        if toggle == "include_evidence_triad":
            assert "SECRET-HELD-L4-RATIONALE-MARKER" not in text_out
        if toggle == "anonymise":
            assert "RWE AG" not in text_out
            assert "DE0007037129" not in text_out


def test_t1_f31_03_layer_b_style_check_flags_without_silent_deletion(api_client):
    """T1-F31-03: style-check flags E8 blocklisted promissory phrases without mutating draft text."""
    draft_text = "Thanks to our engagement, we forced management to guarantee full coal exit disclosure."
    resp = api_client("analyst").post(
        "/api/stewardship/reporting/layer-b/style-check",
        json={"text": draft_text},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["clean"] is False
    flags = body["flags"]
    assert len(flags) >= 2
    for flag in flags:
        for req_key in ("phrase", "match", "category", "suggestion", "line", "start", "end", "context"):
            assert req_key in flag, f"Missing E8 flag key {req_key!r}"
    if "text" in body:
        assert body["text"] == draft_text, "E8 style check MUST NEVER silently rewrite or delete user text"


def test_t1_f31_04_layer_b_clear_e8_and_approver_ratify_report_run(api_client, db_engine):
    """T1-F31-04: Clean E8 brief ratified by Approver persists a compliance-stamped row in stw_report_runs."""
    with db_engine.begin() as conn:
        fx = _seed_voice_reporting_fixture(conn)

    clean_text = (
        "Following constructive investor dialogue, RWE AG published its FY25 capital allocation plan "
        "disclosing lignite decommissioning milestones alongside EU ETS regulatory drivers."
    )
    check_resp = api_client("analyst").post(
        "/api/stewardship/reporting/layer-b/style-check",
        json={"text": clean_text},
    )
    assert check_resp.status_code == 200, check_resp.text
    assert check_resp.json()["clean"] is True

    ratify_resp = api_client("approver_1").post(
        "/api/stewardship/reporting/layer-b/ratify",
        json={
            "framework": "fir_voice",
            "scope": str(fx["rwe_id"]),
            "audience": "external",
            "text": clean_text,
            "anonymise": False,
        },
    )
    assert ratify_resp.status_code in (200, 201), ratify_resp.text
    body = ratify_resp.json()
    run_id = body.get("report_id") or body.get("run_id")
    assert run_id

    with db_engine.connect() as conn:
        assert has_table(conn, "stw_report_runs")
        pk_col = resolve_col(conn, "stw_report_runs", "report_id", "run_id")
        row = conn.execute(
            text(f"SELECT * FROM stw_report_runs WHERE {pk_col} = :rid"),
            {"rid": run_id},
        ).mappings().first()
    assert row is not None, "Ratified Layer B run must persist in stw_report_runs"
    actor_val = row.get("approved_by") or row.get("ratified_by")
    assert str(actor_val).strip().lower() == "approver_1"


def test_t1_f31_05_layer_b_export_md_pdf_pptx(api_client, db_engine):
    """T1-F31-05: Layer B export produces valid .md, .pdf (%PDF), and .pptx (PK\\x03\\x04) binaries."""
    with db_engine.begin() as conn:
        fx = _seed_voice_reporting_fixture(conn)

    clean_text = "Investor dialogue recorded verified 2030 transition disclosure milestones for RWE AG."
    client = api_client("approver_1")
    for fmt in ("md", "pdf", "pptx"):
        resp = client.post(
            "/api/stewardship/reporting/layer-b/export",
            json={
                "framework": "fir_voice",
                "scope": str(fx["rwe_id"]),
                "audience": "external",
                "format": fmt,
                "text": clean_text,
            },
        )
        assert resp.status_code == 200, f"format={fmt} export failed: {resp.text}"
        if fmt == "md":
            decoded = resp.content.decode("utf-8")
            assert "#" in decoded and "RWE AG" in decoded
        elif fmt == "pdf":
            assert resp.content.startswith(b"%PDF")
        else:
            assert resp.content.startswith(b"PK\x03\x04")


# ===========================================================================
# F32 — Standalone Worker (`arp worker run`) & Safe Turn Reaping (5 tests)
# ===========================================================================


class _WorkerSpyScheduler:
    """Opaque-box spy over public `arp.api.deps` scheduler getters."""

    def __init__(self, name: str, sink: set[str]) -> None:
        self.name = name
        self._sink = sink
        sink.add(name)

    def start(self) -> None:
        self._sink.add(self.name)

    def run_once(self) -> None:
        self._sink.add(self.name)

    def tick(self) -> None:
        self._sink.add(self.name)

    def shutdown(self) -> None:
        return


def test_t1_f32_01_worker_cli_help_and_run_once_registers_seven_schedulers_and_plan_worker(
    cli_runner, monkeypatch
):
    """T1-F32-01: `arp worker --help` and `arp worker run --once` execute all 7 schedulers + plan_worker."""
    from arp.api import deps
    from arp.transition_plan import plans

    help_res = cli_runner(["worker", "--help"])
    assert help_res.exit_code == 0, help_res.output
    assert "run" in help_res.output.lower()

    run_help = cli_runner(["worker", "run", "--help"])
    assert run_help.exit_code == 0, run_help.output
    assert "--once" in run_help.output

    invoked_schedulers: set[str] = set()
    plan_worker_called = False

    for sched_name in SEVEN_SCHEDULERS:
        getter = f"get_{sched_name}"
        if hasattr(deps, getter):
            monkeypatch.setattr(
                deps, getter, lambda _n=sched_name: _WorkerSpyScheduler(_n, invoked_schedulers)
            )

    if hasattr(plans, "start_plan_worker"):
        def _spy_plan(*_args: Any, **_kwargs: Any) -> Any:
            nonlocal plan_worker_called
            plan_worker_called = True
            return None

        monkeypatch.setattr(plans, "start_plan_worker", _spy_plan)

    run_res = cli_runner(["worker", "run", "--once"])
    assert run_res.exit_code == 0, run_res.output
    combined_out = f"{run_help.output}\n{run_res.output}".lower()
    for name in SEVEN_SCHEDULERS:
        assert name in invoked_schedulers or name in combined_out, (
            f"Scheduler {name!r} neither invoked via deps nor reported by `arp worker run --once`"
        )
    assert plan_worker_called or "plan_worker" in combined_out or "plan" in combined_out


def test_t1_f32_02_api_lifespan_boots_without_in_process_schedulers_or_unconditional_wipe(
    e2e_env, db_engine, monkeypatch
):
    """T1-F32-02: FastAPI lifespan boots without starting the 7 schedulers or wiping live peer turns."""
    from fastapi.testclient import TestClient

    from arp.api import deps
    from arp.api.main import app

    started_schedulers: list[str] = []

    class _SpyScheduler:
        def __init__(self, name: str) -> None:
            self.name = name

        def start(self) -> None:
            started_schedulers.append(self.name)

        def shutdown(self) -> None:
            return

    for sched_name in SEVEN_SCHEDULERS:
        getter = f"get_{sched_name}"
        if hasattr(deps, getter):
            monkeypatch.setattr(deps, getter, lambda _n=sched_name: _SpyScheduler(_n))

    now = datetime.now(UTC)
    with db_engine.begin() as conn:
        live_turn_id = _insert_running_turn(
            conn, table_name="refine_turns", worker_id="worker-peer-live", heartbeat_at=now,
        )

    with TestClient(app) as client:
        assert client.get("/api/capabilities").status_code in (200, 401)

    assert started_schedulers == [], f"API lifespan MUST NOT launch in-process schedulers: {started_schedulers}"
    with db_engine.connect() as conn:
        status = conn.execute(
            text("SELECT status FROM refine_turns WHERE id = :tid"),
            {"tid": live_turn_id},
        ).scalar_one()
    assert status == "running", "API startup MUST NOT unconditionally reap active peer turns"


def test_t1_f32_03_reap_stale_turn_owned_by_dead_worker_past_timeout(e2e_env, db_engine):
    """T1-F32-03: Stale running turns owned by `worker-dead` past heartbeat timeout are reaped."""
    from arp.refine.turns import reap_stale_turns
    from arp.research_desk.turn import reap_stale_desk_turns

    stale_time = datetime.now(UTC) - timedelta(minutes=30)
    with db_engine.begin() as conn:
        r_id = _insert_running_turn(
            conn, table_name="refine_turns", worker_id="worker-dead", heartbeat_at=stale_time,
        )
        d_id = _insert_running_turn(
            conn, table_name="desk_turns", worker_id="worker-dead", heartbeat_at=stale_time,
        )

    reaped_r = reap_stale_turns(now=datetime.now(UTC))
    reaped_d = reap_stale_desk_turns(now=datetime.now(UTC))
    assert reaped_r >= 1
    assert reaped_d >= 1

    with db_engine.connect() as conn:
        r_status = conn.execute(text("SELECT status FROM refine_turns WHERE id = :id"), {"id": r_id}).scalar_one()
        d_status = conn.execute(text("SELECT status FROM desk_turns WHERE id = :id"), {"id": d_id}).scalar_one()
    assert r_status == "failed"
    assert d_status == "failed"


def test_t1_f32_04_multiworker_active_peer_turn_untouched_when_worker2_reaps(e2e_env, db_engine):
    """T1-F32-04: Active turn owned by `worker-1` with fresh heartbeat stays running when `worker-2` reaps."""
    from arp.refine.turns import reap_stale_turns

    now = datetime.now(UTC)
    with db_engine.begin() as conn:
        cols = table_columns(conn, "refine_turns")
        assert "worker_id" in cols and "heartbeat_at" in cols, (
            "F32 requires `worker_id` and `heartbeat_at` columns on refine_turns"
        )
        live_id = _insert_running_turn(conn, table_name="refine_turns", worker_id="worker-1", heartbeat_at=now)
        dead_id = _insert_running_turn(
            conn, table_name="refine_turns", worker_id="worker-dead", heartbeat_at=now - timedelta(minutes=25),
        )

    reap_stale_turns(now=now)

    with db_engine.connect() as conn:
        live_status = conn.execute(text("SELECT status FROM refine_turns WHERE id = :id"), {"id": live_id}).scalar_one()
        dead_status = conn.execute(text("SELECT status FROM refine_turns WHERE id = :id"), {"id": dead_id}).scalar_one()
    assert live_status == "running", "Fresh peer worker turn MUST remain running under --workers 2"
    assert dead_status == "failed"


def test_t1_f32_05_worker_graceful_sigterm_shutdown(e2e_env):
    """T1-F32-05: `arp worker run` shuts down cleanly with exit code 0 upon receiving SIGTERM."""
    env = os.environ.copy()
    env["ARP_POSTGRES_DSN"] = e2e_env["dsn"]
    env["ARP_SKIP_CUTOVER_CHECK"] = "1"
    proc = subprocess.Popen(
        [sys.executable, "-m", "arp.cli", "worker", "run"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        time.sleep(1.5)
        assert proc.poll() is None, f"Worker exited prematurely: {proc.stderr.read()}"
        proc.send_signal(signal.SIGTERM)
        stdout, stderr = proc.communicate(timeout=10)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
    assert proc.returncode == 0, f"Worker did not exit cleanly on SIGTERM (rc={proc.returncode}): {stderr}\n{stdout}"
    assert "Traceback" not in stderr


# ===========================================================================
# F33 — Enterprise OIDC Auth Provider (`ARP_AUTH_MODE=oidc`) (5 Tier 1 tests)
# ===========================================================================


def test_t1_f33_01_oidc_valid_jwt_resolves_approver_principal_and_grants(e2e_env, monkeypatch):
    """T1-F33-01: Valid RS256 OIDC JWT resolves Principal(role='approver', roles=['holdings_reader','snapshot_reader'])."""
    from fastapi.testclient import TestClient

    from arp.api.main import app

    with _oidc_jwks_env(monkeypatch) as jwks:
        token = jwks.sign(
            "kid-1",
            _oidc_claims(
                jwks.issuer,
                sub="alice@fund.eu",
                role="approver",
                roles=["holdings_reader", "snapshot_reader"],
            ),
        )
        with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
            resp = client.get("/api/me")
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["user_id"].strip().lower() == "alice@fund.eu"
            assert body["role"] == "approver"
            assert set(body.get("roles", [])) >= {"holdings_reader", "snapshot_reader"}


def test_t1_f33_02_oidc_analyst_passes_analyst_and_403_on_approver_endpoint(e2e_env, db_engine, monkeypatch):
    """T1-F33-02: OIDC analyst JWT passes analyst-level endpoint and receives 403 on approver-only activation."""
    from fastapi.testclient import TestClient

    from arp.api.main import app

    with _oidc_jwks_env(monkeypatch) as jwks:
        analyst_tok = jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub="analyst.oidc@fund.eu", role="analyst"))
        with TestClient(app, headers={"Authorization": f"Bearer {analyst_tok}"}) as client:
            r_ok = client.get("/api/stewardship/reporting/layer-a", params={"audience": "internal_audit"})
            assert r_ok.status_code == 200, r_ok.text

            r_forbidden = client.post(
                "/api/stewardship/policies/coverage_policy/activate",
                json={"version": "v2.5-rc1"},
            )
            assert r_forbidden.status_code == 403, f"Expected 403 for OIDC analyst activating policy, got {r_forbidden.status_code}"


def test_t1_f33_03_oidc_viewer_passes_external_layer_a_and_403_on_internal_audit(e2e_env, db_engine, monkeypatch):
    """T1-F33-03: OIDC viewer JWT accesses External Layer A (200) and is rejected on Internal Audit (403)."""
    from fastapi.testclient import TestClient

    from arp.api.main import app

    with db_engine.begin() as conn:
        _seed_voice_reporting_fixture(conn)

    with _oidc_jwks_env(monkeypatch) as jwks:
        viewer_tok = jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub="viewer.oidc@fund.eu", role="viewer"))
        with TestClient(app, headers={"Authorization": f"Bearer {viewer_tok}"}) as client:
            r_ext = client.get("/api/stewardship/reporting/layer-a", params={"audience": "external"})
            assert r_ext.status_code == 200, r_ext.text
            r_int = client.get("/api/stewardship/reporting/layer-a", params={"audience": "internal_audit"})
            assert r_int.status_code == 403, f"Expected 403 for OIDC viewer on internal_audit, got {r_int.status_code}"


def test_t1_f33_04_oidc_four_eyes_distinct_subjects(e2e_env, db_engine, monkeypatch):
    """T1-F33-04: OIDC Four-Eyes enforces distinct JWT subjects (alice@fund.eu stages L4, bob@fund.eu approves)."""
    from fastapi.testclient import TestClient

    from arp.api.main import app

    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="RWE AG", country="DE", sector="Utilities", isin="DE0007037129")
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral")
        obj_id = seed_objective(conn, eng_id, ambition_level="Strategic")

    with _oidc_jwks_env(monkeypatch) as jwks:
        alice_tok = jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub="alice@fund.eu", role="analyst"))
        bob_tok = jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub="bob@fund.eu", role="approver"))
        with (
            TestClient(app, headers={"Authorization": f"Bearer {alice_tok}"}) as alice,
            TestClient(app, headers={"Authorization": f"Bearer {bob_tok}"}) as bob,
        ):
            stage_resp = alice.post(
                "/api/stewardship/voice/assessments",
                json={
                    "case_id": eng_id,
                    "objective_id": obj_id,
                    "assessment_date": "2025-04-10",
                    "influence_level": 4,
                    "investor_described_outputs": "Presented 2030 capex analysis.",
                    "company_acknowledgment": "CFO confirmed capex commitment.",
                    "verifiable_outcomes": "FY25 capex guidance updated.",
                    "external_confounders": "EU ETS carbon price tailwinds.",
                    "supporting_artifact_ref": "FY25 Annual Report p.42",
                    "influence_rationale": "Strong L4 evidence.",
                },
            )
            assert stage_resp.status_code in (200, 201), stage_resp.text
            assessment_id = stage_resp.json()["assessment_id"]

            val_resp = bob.post(
                f"/api/stewardship/voice/{assessment_id}/validate",
                json={"decision": "Approved", "validator_name": "spoofed_user", "validator_comment": "Verified."},
            )
            assert val_resp.status_code == 200, val_resp.text

    with db_engine.connect() as conn:
        row = conn.execute(
            text("SELECT assessed_by, validator_name, validation_status FROM stw_evidence_assessments WHERE assessment_id = :aid"),
            {"aid": assessment_id},
        ).mappings().one()
    assert row["assessed_by"].strip().lower() == "alice@fund.eu"
    assert row["validator_name"].strip().lower() == "bob@fund.eu"
    assert row["validation_status"] == "Approved"


def test_t1_f33_05_oidc_jwks_kid_rotation_refreshes_cleanly(e2e_env, monkeypatch):
    """T1-F33-05: Rotating JWKS signing key from kid-1 to kid-2 verifies new JWTs without restarting API."""
    from fastapi.testclient import TestClient

    from arp.api.main import app

    with _oidc_jwks_env(monkeypatch) as jwks:
        tok_1 = jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub="rotator@fund.eu", role="viewer"))
        with TestClient(app) as client:
            r1 = client.get("/api/stewardship/mandates", headers={"Authorization": f"Bearer {tok_1}"})
            assert r1.status_code == 200, r1.text

            jwks.add_key("kid-2")
            tok_2 = jwks.sign("kid-2", _oidc_claims(jwks.issuer, sub="rotator@fund.eu", role="viewer"))
            r2 = client.get("/api/stewardship/mandates", headers={"Authorization": f"Bearer {tok_2}"})
            assert r2.status_code == 200, f"JWKS kid-2 rotation failed: {r2.text}"


# ===========================================================================
# F34 — Hot-Path `# shortcut:` Fixes & `legacy_companies` Retirement (5 tests)
# ===========================================================================


def test_t1_f34_01_waiting_cache_hit_on_consecutive_reads(api_client, monkeypatch):
    """T1-F34-01: Two consecutive GET /api/waiting calls without mutations serve the second from cache."""
    from arp.api.routers import waiting as waiting_router

    call_count = 0
    orig_flow = waiting_router.flow

    def _counting_flow(*args: Any, **kwargs: Any) -> Any:
        nonlocal call_count
        call_count += 1
        return orig_flow(*args, **kwargs)

    monkeypatch.setattr(waiting_router, "flow", _counting_flow)
    client = api_client("analyst")
    r1 = client.get("/api/waiting")
    r2 = client.get("/api/waiting")
    assert r1.status_code == 200, r1.text
    assert r2.status_code == 200, r2.text
    assert r1.json() == r2.json()
    assert call_count == 1, f"Expected waiting.py cache hit (1 flow() call), got {call_count}"


def test_t1_f34_02_waiting_cache_invalidates_after_ratify_mutation(api_client, db_engine):
    """T1-F34-02: GET /api/waiting immediately invalidates after a triage/decision mutation."""
    with db_engine.begin() as conn:
        fx = _seed_voice_reporting_fixture(conn)

    approver = api_client("approver_1")
    before = approver.get("/api/waiting")
    assert before.status_code == 200, before.text

    triage_resp = approver.get("/api/stewardship/triage", params={"status": "pending"})
    assert triage_resp.status_code == 200, triage_resp.text
    pending_items = _extract_rows(triage_resp.json())
    assert len(pending_items) >= 1, f"Expected pending triage item for held L4 {fx['obj_held']}"
    target_id = pending_items[0].get("item_id") or pending_items[0].get("id")

    ratify = approver.post(
        f"/api/stewardship/triage/{target_id}/ratify",
        json={"mode": "primary", "rationale": "Approved after Four-Eyes check"},
    )
    assert ratify.status_code == 200, ratify.text

    after = approver.get("/api/waiting")
    assert after.status_code == 200, after.text
    assert after.json() != before.json() or sum(
        v for v in after.json().values() if isinstance(v, int)
    ) < sum(v for v in before.json().values() if isinstance(v, int))


def test_t1_f34_03_argus_documents_mtime_size_hash_cache_avoids_rehash(tmp_path, monkeypatch):
    """T1-F34-03: argus/documents.py caches SHA256 by (mtime, size) avoiding re-hashing unchanged files."""
    import hashlib

    from arp.argus import documents as argus_docs
    from arp.argus.flows import ArgusFlow
    from arp.schemas.common import CompanyRef
    from arp.storage.document_store import DocumentContentStore

    docs_dir = tmp_path / "docs"
    checks_dir = tmp_path / "checks"
    disc_dir = tmp_path / "discovery"
    comp_dir = docs_dir / "comp_rwe" / "annual_report"
    comp_dir.mkdir(parents=True)
    report = comp_dir / "rwe-annual-report-2025.txt"
    report.write_text(("RWE AG Annual Report 2025 decarbonisation capital allocation " * 10), encoding="utf-8")

    flow = ArgusFlow(
        flow_id="flow_cache_t1",
        name="Cache Test",
        reporting_year=2025,
        companies=[CompanyRef(company_id="comp_rwe", name="RWE AG")],
    )
    content_store = DocumentContentStore(tmp_path / "content")

    sha_calls = 0
    orig_sha256 = hashlib.sha256

    def _counting_sha256(*args: Any, **kwargs: Any) -> Any:
        nonlocal sha_calls
        sha_calls += 1
        return orig_sha256(*args, **kwargs)

    monkeypatch.setattr(argus_docs.hashlib, "sha256", _counting_sha256)

    first = argus_docs.flow_files(
        flow, documents_dir=docs_dir, content_store=content_store, checks_dir=checks_dir, discovery_state_dir=disc_dir,
    )
    calls_after_first = sha_calls
    second = argus_docs.flow_files(
        flow, documents_dir=docs_dir, content_store=content_store, checks_dir=checks_dir, discovery_state_dir=disc_dir,
    )
    assert len(first) == 1 and len(second) == 1
    assert first[0].content_key == second[0].content_key
    assert sha_calls == calls_after_first, (
        f"Expected (mtime, size) hash cache hit on 2nd flow_files call, saw {sha_calls - calls_after_first} extra hashes"
    )


def test_t1_f34_04_review_decide_bulk_approve_n5_hoists_ratings_pass_once(e2e_env, monkeypatch):
    """T1-F34-04: Bulk-approving N=5 barrier items executes Ratings evaluation pass exactly ONCE."""
    from arp.api.auth import Principal
    from arp.api.deps import get_run_store
    from arp.config import get_settings
    from arp.review.decide import bulk_accept
    from arp.schemas.review import BulkAcceptRequest, BulkItem
    from arp.transition_barrier.ratings import Ratings

    run_store = get_run_store()
    run_id, bulk_items = _seed_barrier_bulk_run(run_store, n_items=5)

    ratings_passes = 0
    orig_init = Ratings.__init__

    def _counting_init(self: Any, *args: Any, **kwargs: Any) -> None:
        nonlocal ratings_passes
        ratings_passes += 1
        orig_init(self, *args, **kwargs)

    monkeypatch.setattr(Ratings, "__init__", _counting_init)

    principal = Principal(user_id="approver_1", name="Approver One", role="approver", roles=[])
    req = BulkAcceptRequest(run_id=run_id, items=[BulkItem(**it) for it in bulk_items])
    out = bulk_accept(run_store, req, principal, settings=get_settings(), content_store=None)

    assert out["accepted"] == 5
    assert ratings_passes == 1, f"Expected Ratings pass hoisted once for bulk N=5, got {ratings_passes} passes"


def test_t1_f34_05_full_m1_m4_read_walkthrough_with_empty_legacy_companies(api_client, db_engine):
    """T1-F34-05: Full M1-M4 API read walkthrough succeeds with `legacy_companies` completely empty."""
    with db_engine.begin() as conn:
        if has_table(conn, "legacy_companies"):
            conn.execute(text("DELETE FROM legacy_companies"))
        fx = _seed_voice_reporting_fixture(conn)
        seed_holding(
            conn, fx["rwe_id"], portfolio_id="nordic", security_id="sec_rwe_m5",
            isin="DE0007037129", asset_class="equity", market_value_eur=135_000_000.0, as_of_date="2026-04-15",
        )
        seed_field_observation(conn, fx["rwe_id"], "composite_risk_score", canonical_value=82.0)

    client = api_client("analyst")
    endpoints = [
        "/api/portfolio/monitor",
        "/api/stewardship/lifecycle/candidates",
        f"/api/stewardship/issuers/{fx['rwe_id']}/warroom",
        "/api/stewardship/triage",
        "/api/stewardship/clients/nordic/portal",
        "/api/stewardship/reporting/layer-a?audience=external",
    ]
    for url in endpoints:
        resp = client.get(url)
        assert resp.status_code == 200, f"Endpoint {url} failed with empty legacy_companies: {resp.text}"
