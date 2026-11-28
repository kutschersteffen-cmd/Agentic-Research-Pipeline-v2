"""Tests for Feature F02: Tiered Four-Eyes RBAC, Rule R1 'model' guard, and Principal normalization."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, authorize, current_user
from arp.api.deps import settings_dep
from arp.api.main import app
from arp.config import Settings
from arp.db.models import Company
from arp.db.session import transaction
from arp.storage.postgres_models import StwCompanyModel, StwEngagementModel, StwObjectiveModel

pytestmark = pytest.mark.usefixtures("pg")


def _make_users_file(tmp_path: Path) -> Path:
    path = tmp_path / "users.json"
    path.write_text(
        json.dumps(
            {
                "users": [
                    {"token": "tok_viewer", "user_id": "v_one", "name": "Viewer", "role": "viewer"},
                    {"token": "tok_analyst", "user_id": "  Alice_Analyst  ", "name": "Alice", "role": "analyst"},
                    {"token": "tok_approver1", "user_id": "Bob_Approver", "name": "Bob", "role": "approver"},
                    {"token": "tok_approver2", "user_id": "Carol_Approver", "name": "Carol", "role": "approver"},
                ]
            }
        ),
        encoding="utf-8",
    )
    return path


@pytest.fixture
def rbac_client(pg, tmp_path):
    users_file = _make_users_file(tmp_path)
    saved_overrides = dict(app.dependency_overrides)
    app.dependency_overrides.pop(authorize, None)
    app.dependency_overrides.pop(current_user, None)
    app.dependency_overrides[settings_dep] = lambda: Settings(
        postgres_dsn=pg,
        users_file=users_file,
        auth_mode="local",
        stewardship_streams_dir=tmp_path / "streams",
    )
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(saved_overrides)


def _h(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_case(dsn: str) -> tuple[uuid.UUID, str, str]:
    cuuid = uuid.uuid4()
    with transaction(dsn) as s:
        s.add(Company(id=cuuid, name="RWE AG", sector="Utilities"))
        s.add(StwCompanyModel(company_id="rwe_1", name="RWE AG", sector="Utilities"))
        s.flush()
        s.add(
            StwEngagementModel(
                engagement_id="case_rwe_1",
                company_id="rwe_1",
                company_uuid=cuuid,
                theme="climate_transition",
                status="open",
                interaction_class="Engagement",
                collaboration_mode="Individual",
                coalition_role="N/A (Individual)",
            )
        )
        s.flush()
        s.add(
            StwObjectiveModel(
                objective_id="obj_rwe_1",
                engagement_id="case_rwe_1",
                description="Adopt 2030 coal phase-out milestone",
                status="open",
            )
        )
    return cuuid, "case_rwe_1", "obj_rwe_1"


def test_me_normalizes_principal_and_rejects_model(rbac_client):
    r = rbac_client.get("/api/me", headers=_h("tok_analyst"))
    assert r.status_code == 200
    assert r.json()["user_id"] == "alice_analyst"

    for bad_id in ("model", "MODEL", "  Model  "):
        app.dependency_overrides[current_user] = lambda bad=bad_id: Principal(user_id=bad, name="Bot", role="approver")
        try:
            res = rbac_client.get("/api/me")
            assert res.status_code == 403
        finally:
            app.dependency_overrides.pop(current_user, None)


def test_layer_a_external_vs_internal_audit_rbac(pg, rbac_client):
    _seed_case(pg)
    # Viewer can read external (52 cols) but is blocked (403) from internal_audit (53 cols)
    r_ext = rbac_client.get("/api/stewardship/reporting/layer-a?audience=external", headers=_h("tok_viewer"))
    assert r_ext.status_code == 200
    assert r_ext.json()["column_count"] == 52

    r_int_viewer = rbac_client.get("/api/stewardship/reporting/layer-a?audience=internal_audit", headers=_h("tok_viewer"))
    assert r_int_viewer.status_code == 403

    r_int_analyst = rbac_client.get("/api/stewardship/reporting/layer-a?audience=internal_audit", headers=_h("tok_analyst"))
    assert r_int_analyst.status_code == 200
    assert r_int_analyst.json()["column_count"] == 53


def test_voice_l3_four_eyes_and_zero_leakage_masking(pg, rbac_client):
    _cuuid, case_id, obj_id = _seed_case(pg)

    payload = {
        "case_id": case_id,
        "objective_id": obj_id,
        "assessment_date": "2026-11-15",
        "investor_described_outputs": "Presented transition gap memo to CFO",
        "company_acknowledgment": "CFO acknowledged capex alignment need",
        "verifiable_outcomes": "Published revised 2030 capex allocation",
        "external_confounders": "EU ETS carbon price increase",
        "influence_level": 4,
        "influence_rationale": "Sensitive unvalidated rationale that must stay masked until approved",
        "supporting_artifact_ref": "doc:rwe_2026_ar",
    }
    # Viewer cannot submit
    assert rbac_client.post("/api/stewardship/voice/assessments", json=payload, headers=_h("tok_viewer")).status_code == 403

    # Approver 1 submits L4 claim (held pending validation)
    r_create = rbac_client.post("/api/stewardship/voice/assessments", json=payload, headers=_h("tok_approver1"))
    assert r_create.status_code == 200, r_create.text
    assessment_id = r_create.json()["assessment_id"]
    assert r_create.json()["assessed_by"] == "bob_approver"
    assert r_create.json()["validation_status"] == "Pending Review"

    # External Layer A strictly masks the held L4 claim (Rule R7 zero-leakage)
    ext_rows = rbac_client.get("/api/stewardship/reporting/layer-a?audience=external", headers=_h("tok_viewer")).json()["rows"]
    assert len(ext_rows) == 1
    assert ext_rows[0]["reportable_influence_level"] is None
    assert ext_rows[0]["influence_rationale"] == "Held pending four-eyes validation"
    assert "NULL (MASKED)" in ext_rows[0]["voice_derivation_formula"]

    # Analyst cannot validate (403); same approver cannot self-validate (403)
    assert (
        rbac_client.post(
            f"/api/stewardship/voice/{assessment_id}/validate",
            json={"decision": "Approved", "validator_comment": "try"},
            headers=_h("tok_analyst"),
        ).status_code
        == 403
    )
    assert (
        rbac_client.post(
            f"/api/stewardship/voice/{assessment_id}/validate",
            json={"decision": "Approved", "validator_comment": "self"},
            headers=_h("tok_approver1"),
        ).status_code
        == 403
    )

    # Distinct approver 2 validates -> external Layer A unmasks L4!
    r_val = rbac_client.post(
        f"/api/stewardship/voice/{assessment_id}/validate",
        json={"decision": "Approved", "validator_comment": "Verified against AGM transcript"},
        headers=_h("tok_approver2"),
    )
    assert r_val.status_code == 200, r_val.text
    assert r_val.json()["validator_name"] == "carol_approver"
    ext_after = rbac_client.get("/api/stewardship/reporting/layer-a?audience=external", headers=_h("tok_viewer")).json()["rows"]
    assert ext_after[0]["reportable_influence_level"] == 4


def test_selection_lifecycle_tiered_four_eyes(pg, rbac_client):
    cuuid, _, _ = _seed_case(pg)

    # Analyst can directly ratify a Letter CONTINUE action
    r_cont = rbac_client.post(
        f"/api/stewardship/lifecycle/{cuuid}/ratify",
        json={"proposed_tier": "letter", "actions": [{"programme_id": "climate", "action": "CONTINUE"}]},
        headers=_h("tok_analyst"),
    )
    assert r_cont.status_code == 200, r_cont.text

    # Analyst stages a TERMINATE without exit_reason_code -> 422
    r_bad_term = rbac_client.put(
        f"/api/stewardship/lifecycle/{cuuid}/stage",
        json={"proposed_tier": "bilateral", "actions": [{"programme_id": "climate", "action": "TERMINATE"}]},
        headers=_h("tok_analyst"),
    )
    assert r_bad_term.status_code == 422

    # Approver 1 stages a TERMINATE with valid exit_reason_code
    r_stage = rbac_client.put(
        f"/api/stewardship/lifecycle/{cuuid}/stage",
        json={
            "proposed_tier": "bilateral",
            "actions": [{"programme_id": "climate", "action": "TERMINATE", "exit_reason_code": "objectives_met"}],
        },
        headers=_h("tok_approver1"),
    )
    assert r_stage.status_code == 200, r_stage.text
    assert r_stage.json()["four_eyes_required"] is True

    # Analyst blocked (403); same approver 1 blocked (403); distinct approver 2 succeeds (200)
    assert rbac_client.post(f"/api/stewardship/lifecycle/{cuuid}/ratify", json={}, headers=_h("tok_analyst")).status_code == 403
    assert rbac_client.post(f"/api/stewardship/lifecycle/{cuuid}/ratify", json={}, headers=_h("tok_approver1")).status_code == 403
    r_ok = rbac_client.post(f"/api/stewardship/lifecycle/{cuuid}/ratify", json={}, headers=_h("tok_approver2"))
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json()["events"][0]["exit_reason_code"] == "objectives_met"
