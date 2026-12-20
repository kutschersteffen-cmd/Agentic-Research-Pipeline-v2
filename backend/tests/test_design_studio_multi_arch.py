"""Tests for Design Studio Multi-Architecture Scoring Engine, Canvas DAG & Schema Endpoints (PR 2)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api.routers.design_studio import router as design_studio_router
from arp.domains.transition.frameworks import (
    CanvasGraph,
    FrameworkVersion,
    check_scoring,
    default_scoring,
    seed_document,
)
from arp.domains.transition.scoring_architectures import (
    CANVAS_TEMPLATES,
    build_framework_json_schema,
    compare_paradigms,
    evaluate_architecture,
    evaluate_canvas_graph,
    validate_architecture,
    validate_canvas_graph,
    validate_framework_payload,
)
from arp.domains.transition.store import Invalid


def test_backward_compatibility_with_climate_transition_seed() -> None:
    doc = seed_document()
    model = FrameworkVersion.model_validate(doc)
    assert model.scoring.architecture == "pillar"
    assert model.scoring.paradigm == "weighted"
    assert model.scoring.scale_config.min == 0.0
    assert model.scoring.scale_config.max == 100.0
    check_scoring(model.scoring.model_dump())


def test_flat_checklist_mandatory_cap_and_override() -> None:
    scoring = {
        **default_scoring(),
        "architecture": "flat",
        "flat_config": {"mode": "pct", "mandatory_policy": "cap", "mandatory_cap": 45.0},
        "grades": [{"grade": "T4", "min": 85}, {"grade": "T3", "min": 65}, {"grade": "T2", "min": 40}, {"grade": "T1", "min": 0}],
    }
    indicators = [
        {"key": "m1", "name": "Mandatory Gate", "type": "boolean", "pass_op": "==", "pass_value": True, "mandatory": True},
        {"key": "i1", "name": "Opt 1", "type": "boolean", "pass_op": "==", "pass_value": True, "mandatory": False},
        {"key": "i2", "name": "Opt 2", "type": "boolean", "pass_op": "==", "pass_value": True, "mandatory": False},
        {"key": "i3", "name": "Opt 3", "type": "boolean", "pass_op": "==", "pass_value": True, "mandatory": False},
    ]
    res = evaluate_architecture(scoring, indicators, {"m1": False, "i1": True, "i2": True, "i3": True})
    assert res.final_score == 45.0
    assert res.mandatory_breaches == ["m1"]
    assert res.grade == "T2"
    assert len(res.flat_matrix) == 4


def test_staged_maturity_non_compensatory_staircase() -> None:
    scoring = {
        **default_scoring(),
        "architecture": "staged",
        "staged_config": {"stages": 3, "unlock_pct": 75.0, "require_mandatory_per_stage": True},
    }
    indicators = [
        {"key": "s1", "name": "S1", "type": "boolean", "stage": 1, "mandatory": True},
        {"key": "s2a", "name": "S2a", "type": "boolean", "stage": 2, "mandatory": False},
        {"key": "s2b", "name": "S2b", "type": "boolean", "stage": 2, "mandatory": False},
        {"key": "s3", "name": "S3", "type": "boolean", "stage": 3, "mandatory": False},
    ]
    res = evaluate_architecture(scoring, indicators, {"s1": True, "s2a": True, "s2b": False, "s3": True})
    assert res.staged_staircase[0].unlocked is True
    assert res.staged_staircase[1].unlocked is False
    assert res.staged_staircase[1].blockers == ["s2b"]
    assert res.staged_staircase[2].unlocked is False


def test_power_mean_all_zero_guard_and_five_paradigms() -> None:
    scoring = {**default_scoring(), "architecture": "pillar", "paradigm": "powermean", "power_mean_p": 0.0}
    zero_scores = {c["id"]: 0.0 for c in scoring["components"]}
    cmp_zero = compare_paradigms(scoring, zero_scores, p_override=0.0)
    pm = next(r for r in cmp_zero.results if r.paradigm == "powermean")
    assert pm.score == 0.0
    assert len(cmp_zero.results) == 5
    assert len(cmp_zero.power_mean_curve) == 6

    mixed = {"ambition": 90.0, "levers": 80.0, "resources": 30.0, "governance": 70.0, "delivery": 60.0}
    cmp_mixed = compare_paradigms(scoring, mixed, p_override=0.5)
    by_name = {r.paradigm: r.score for r in cmp_mixed.results}
    assert by_name["weighted"] > by_name["ladder"]


def test_user_defined_scale_config_validation() -> None:
    scoring = {
        **default_scoring(),
        "scale_config": {"min": 1.0, "max": 5.0, "unit": "pts"},
        "grades": [{"grade": "5 - Leader", "min": 4.2}, {"grade": "3 - Mid", "min": 2.5}, {"grade": "1 - Laggard", "min": 1.0}],
    }
    check_scoring(scoring)
    assert validate_architecture(scoring).valid is True

    bad_bounds = {**scoring, "scale_config": {"min": 5.0, "max": 5.0, "unit": "pts"}}
    with pytest.raises(Invalid):
        check_scoring(bad_bounds)


def test_canvas_dag_cycle_detection_and_evaluation() -> None:
    cyclic = CanvasGraph.model_validate(
        {
            "nodes": [
                {"id": "a", "kind": "group", "label": "A"},
                {"id": "b", "kind": "group", "label": "B"},
            ],
            "edges": [
                {"id": "e1", "source": "a", "target": "b"},
                {"id": "e2", "source": "b", "target": "a"},
            ],
        }
    )
    chk = validate_canvas_graph(cyclic)
    assert chk.valid is False
    assert set(chk.cycle_nodes) == {"a", "b"}

    tpl = CANVAS_TEMPLATES[0].graph
    res = evaluate_canvas_graph(
        tpl,
        default_scoring(),
        [],
        {"tpt_4_3_ghg_2030_target_pct": 80, "tpt_2_4_financial_plan_capex_pct": 80, "tpt_2_3_policies_conditions": 10},
    )
    assert res.final_score == 45.0
    assert "e4" in res.fired_edges


def test_json_schema_2020_12_and_payload_validator() -> None:
    fw = {
        "name": "Test FW",
        "indicators": [
            {"key": "capex_pct", "name": "Low-Carbon CapEx", "type": "percentage", "mandatory": True, "min_val": 0, "max_val": 100},
            {"key": "pathway", "name": "Pathway", "type": "enum", "mandatory": False, "enum_values": ["1.5C", "2C"]},
        ],
    }
    schema = build_framework_json_schema(fw)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["required"] == ["capex_pct"]

    bad = validate_framework_payload(fw, {"capex_pct": 150, "pathway": "3C"})
    assert bad.valid is False
    assert {e.code for e in bad.errors} == {"range_max", "enum_invalid"}

    good = validate_framework_payload(fw, {"capex_pct": 65, "pathway": "1.5C"})
    assert good.valid is True


def test_canvas_templates_http_route() -> None:
    app = FastAPI()
    app.include_router(design_studio_router)
    client = TestClient(app)
    res = client.get("/api/design-studio/canvas-templates")
    assert res.status_code == 200
    assert len(res.json()["templates"]) == 3
