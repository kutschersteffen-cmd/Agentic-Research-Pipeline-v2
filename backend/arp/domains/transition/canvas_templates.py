"""Starter graphs for the Visual Rating Canvas of the Rating Architect. Every indicator node names a key of the
reference library. The canvas is drawn and saved with a draft; no engine scores it yet (spec design-studio-one-engine)."""

from __future__ import annotations

from pydantic import BaseModel

from arp.domains.transition.frameworks import CanvasGraph


class CanvasTemplate(BaseModel):
    id: str
    name: str
    description: str
    graph: CanvasGraph


class CanvasTemplateList(BaseModel):
    templates: list[CanvasTemplate]


CANVAS_TEMPLATES: list[CanvasTemplate] = [
    CanvasTemplate(
        id="tpl_transition_gate",
        name="Transition Gate (Ambition + CapEx → Rule Cap)",
        description="Combines Ambition & CapEx indicator groups with a Fossil Phase-Out conditional rule gate.",
        graph=CanvasGraph.model_validate(
            {
                "nodes": [
                    {"id": "n_amb", "kind": "indicator", "label": "2030 GHG Target (%)", "x": 40, "y": 40, "config": {"key": "tpt_4_3_ghg_2030_target_pct"}},
                    {"id": "n_cap", "kind": "indicator", "label": "Low-Carbon CapEx (%)", "x": 40, "y": 150, "config": {"key": "tpt_2_4_financial_plan_capex_pct"}},
                    {"id": "n_fos", "kind": "indicator", "label": "Unabated Fossil CapEx (%)", "x": 40, "y": 260, "config": {"key": "tpt_2_3_policies_fossil_capex_pct"}},  # gitleaks:allow
                    {"id": "n_grp", "kind": "group", "label": "Core Transition Score", "x": 300, "y": 90, "config": {"mode": "weighted"}},
                    {"id": "n_rul", "kind": "rule", "label": "Fossil Cap Gate (≤ 45)", "x": 540, "y": 150, "config": {"op": "<", "threshold": 50, "action": "cap", "amount": 45}},
                    {"id": "n_bkt", "kind": "bucket", "label": "Rating Scale Output", "x": 790, "y": 150, "config": {}},
                ],
                "edges": [
                    {"id": "e1", "source": "n_amb", "target": "n_grp", "port": "main", "weight": 0.5},
                    {"id": "e2", "source": "n_cap", "target": "n_grp", "port": "main", "weight": 0.5},
                    {"id": "e3", "source": "n_grp", "target": "n_rul", "port": "main", "weight": 1.0},
                    {"id": "e4", "source": "n_fos", "target": "n_rul", "port": "cond", "weight": 1.0},
                    {"id": "e5", "source": "n_rul", "target": "n_bkt", "port": "main", "weight": 1.0},
                ],
            }
        ),
    ),
    CanvasTemplate(
        id="tpl_empty",
        name="Empty Canvas",
        description="Blank Visual Rating Canvas with a single Rating Scale output node.",
        graph=CanvasGraph.model_validate(
            {
                "nodes": [{"id": "n_bkt", "kind": "bucket", "label": "Rating Scale Output", "x": 520, "y": 160, "config": {}}],
                "edges": [],
            }
        ),
    ),
]
