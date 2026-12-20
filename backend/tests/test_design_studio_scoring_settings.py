"""Design Studio scoring settings (spec design-studio-one-engine): which saved settings `framework_engine` scores, the
canvas cycle check on save, the starter canvases, and the shape of `FrameworkScoring`."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api.routers.design_studio import router as design_studio_router
from arp.core.auth import Principal
from arp.domains.transition.canvas_templates import CANVAS_TEMPLATES
from arp.domains.transition.frameworks import (
    FrameworkScoring,
    FrameworkVersion,
    check_scored,
    check_scoring,
    default_scoring,
    ratify,
    seed_document,
    unscored_settings,
)
from arp.domains.transition.reference_library import get_reference_library
from arp.domains.transition.store import Invalid

CYCLE = {"nodes": [{"id": "a", "kind": "group", "label": "A"}, {"id": "b", "kind": "group", "label": "B"}],
         "edges": [{"source": "a", "target": "b"}, {"source": "b", "target": "a"}]}


def test_backward_compatibility_with_climate_transition_seed() -> None:
    model = FrameworkVersion.model_validate(seed_document())
    assert model.scoring.model_dump(exclude_none=True) == default_scoring()
    check_scoring(model.scoring.model_dump(exclude_none=True))


def test_scale_config_is_checked_on_save() -> None:
    scoring = {
        **default_scoring(),
        "scale_config": {"min": 1.0, "max": 5.0, "unit": "pts"},
        "grades": [{"grade": "5 - Leader", "min": 4.2}, {"grade": "3 - Mid", "min": 2.5}, {"grade": "1 - Laggard", "min": 1.0}],
    }
    check_scoring(scoring)
    with pytest.raises(Invalid):
        check_scoring({**scoring, "scale_config": {"min": 5.0, "max": 5.0, "unit": "pts"}})


def test_default_settings_are_scored_and_the_others_are_named() -> None:
    assert unscored_settings(default_scoring()) == []
    explicit = {**default_scoring(), "architecture": "pillar", "scale_config": {"min": 0, "max": 100, "unit": "pts"},
                "rules": [{**default_scoring()["rules"][0], "logic": "AND", "conditions": []}]}
    assert unscored_settings(explicit) == []  # AC-12: explicit defaults and an empty condition list are fine
    rule = {**default_scoring()["rules"][0], "logic": "AND", "conditions": [{"reads": "barrier", "field": "technology", "comparator": "eq", "value": "blocks"}]}
    assert unscored_settings({**default_scoring(), "architecture": "flat"}) == ["architecture flat"]
    assert unscored_settings({**default_scoring(), "scale_config": {"min": 1.0, "max": 10.0}}) == ["rating scale 1 to 10"]
    assert unscored_settings({**default_scoring(), "rules": [rule]}) == ["compound rule conditions"]
    everything = {**default_scoring(), "architecture": "staged", "scale_config": {"min": 0.0, "max": 5.0}, "rules": [rule]}
    with pytest.raises(Invalid, match=r"^Not scored yet: architecture staged; rating scale 0 to 5; compound rule conditions\.$"):
        check_scored(everything)


def test_ratify_refuses_what_submit_would_have_refused() -> None:  # AC-13
    doc = {**seed_document(), "status": "to_ratify", "author": "someone", "scoring": {**default_scoring(), "architecture": "canvas"}}
    with pytest.raises(Invalid, match=r"^Not scored yet: architecture canvas\.$"):
        ratify(doc, Principal(user_id="approver1", name="approver1", role="approver"))


def test_a_cycle_in_a_canvas_is_refused_on_save() -> None:  # AC-21, AC-21c
    with pytest.raises(Invalid, match=r"^Cycle in the canvas: a, b\.$"):
        check_scoring({**default_scoring(), "canvas_graph": CYCLE})
    loop = {"nodes": [{"id": "a", "kind": "group", "label": "A"}], "edges": [{"source": "a", "target": "a"}]}
    with pytest.raises(Invalid, match=r"^Cycle in the canvas: a\.$"):
        check_scoring({**default_scoring(), "canvas_graph": loop})
    check_scoring({**default_scoring(), "canvas_graph": CANVAS_TEMPLATES[0].graph.model_dump()})


def test_scoring_has_no_paradigm_fields() -> None:  # AC-23
    assert not {"paradigm", "power_mean_p", "matrix_config", "notching_config", "ladder_config"} & set(FrameworkScoring.model_fields)


def test_canvas_templates_use_reference_library_keys() -> None:  # AC-22
    app = FastAPI()
    app.include_router(design_studio_router)
    templates = TestClient(app).get("/api/design-studio/canvas-templates").json()["templates"]
    assert [t["id"] for t in templates] == ["tpl_transition_gate", "tpl_empty"]
    keys = {i.key for i in get_reference_library().indicators}
    used = {n["config"]["key"] for t in templates for n in t["graph"]["nodes"] if n["kind"] == "indicator"}
    assert used and used <= keys
