"""Deterministic ChartSpec -> Vega-Lite -> SVG/PNG renderer using vl-convert-python (Feature F17, Rules R2 & R5)."""

from __future__ import annotations

import math
from typing import Any

import vl_convert as vlc

from arp.schemas.chart_spec import ChartSpec

_VEGA_LITE_SCHEMA = "https://vega.github.io/schema/vega-lite/v5.json"


def _sanitize_number(value: Any) -> Any:
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return 0.0
    return value


def _sanitize_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: _sanitize_number(v) for k, v in row.items()} for row in rows]


def _pareto_rows(rows: list[dict[str, Any]], y_field: str) -> list[dict[str, Any]]:
    if not rows:
        return []
    ordered = sorted(rows, key=lambda r: float(r.get(y_field) or 0.0), reverse=True)
    total = sum(max(0.0, float(r.get(y_field) or 0.0)) for r in ordered)
    running = 0.0
    out: list[dict[str, Any]] = []
    for idx, row in enumerate(ordered):
        val = max(0.0, float(row.get(y_field) or 0.0))
        running += val
        cum = (100.0 if idx == len(ordered) - 1 else round((running / total) * 100.0, 2)) if total > 0 else 0.0
        out.append({**row, "cumulative_pct": cum})
    return out


def _empty_spec(spec: ChartSpec) -> dict[str, Any]:
    return {
        "$schema": _VEGA_LITE_SCHEMA,
        "width": 640,
        "height": 320,
        "title": {"text": spec.title, "subtitle": spec.subtitle or "No data available (EUR)"},
        "data": {"values": [{"msg": "No data matching selection"}]},
        "mark": {"type": "text", "fontSize": 14, "color": "#64748b"},
        "encoding": {"text": {"field": "msg", "type": "nominal"}},
    }


def _encoding_for_standard(spec: ChartSpec) -> tuple[Any, dict[str, Any]]:
    x_title = spec.x_label or spec.x_field
    y_title = spec.y_label or (f"{spec.y_field} ({spec.unit})" if spec.unit else spec.y_field)
    if spec.chart_type == "bar":
        return (
            {"type": "bar", "cornerRadiusEnd": 3},
            {
                "x": {"field": spec.x_field, "type": "nominal", "sort": "-y", "title": x_title},
                "y": {"field": spec.y_field, "type": "quantitative", "title": y_title},
                **(
                    {"color": {"field": spec.color_field, "type": "nominal"}}
                    if spec.color_field
                    else {"color": {"value": "#0f766e"}}
                ),
            },
        )
    if spec.chart_type == "stacked":
        color_field = spec.color_field or "series"
        return (
            {"type": "bar"},
            {
                "x": {"field": spec.x_field, "type": "nominal", "title": x_title},
                "y": {"field": spec.y_field, "type": "quantitative", "stack": "zero", "title": y_title},
                "color": {"field": color_field, "type": "nominal"},
            },
        )
    if spec.chart_type == "bubble":
        enc: dict[str, Any] = {
            "x": {"field": spec.x_field, "type": "quantitative", "title": x_title},
            "y": {"field": spec.y_field, "type": "quantitative", "title": y_title},
        }
        if spec.size_field:
            enc["size"] = {"field": spec.size_field, "type": "quantitative"}
        if spec.color_field:
            enc["color"] = {"field": spec.color_field, "type": "nominal"}
        return {"type": "circle", "opacity": 0.8}, enc
    if spec.chart_type == "heatmap":
        color_field = spec.color_field or spec.y_field
        return (
            {"type": "rect"},
            {
                "x": {"field": spec.x_field, "type": "nominal", "title": x_title},
                "y": {"field": spec.y_field, "type": "nominal", "title": spec.y_label or spec.y_field},
                "color": {"field": color_field, "type": "quantitative", "scale": {"scheme": "orangered"}},
            },
        )
    if spec.chart_type == "donut":
        color_field = spec.color_field or spec.x_field
        return (
            {"type": "arc", "innerRadius": 55},
            {
                "theta": {"field": spec.y_field, "type": "quantitative", "stack": True},
                "color": {"field": color_field, "type": "nominal", "title": x_title},
            },
        )
    # trend
    enc_trend: dict[str, Any] = {
        "x": {"field": spec.x_field, "type": "ordinal", "title": x_title},
        "y": {"field": spec.y_field, "type": "quantitative", "title": y_title},
    }
    if spec.color_field:
        enc_trend["color"] = {"field": spec.color_field, "type": "nominal"}
    return {"type": "line", "point": True, "strokeWidth": 2}, enc_trend


def to_vegalite_spec(spec: ChartSpec) -> dict[str, Any]:
    """Convert a validated EUR ``ChartSpec`` into a deterministic Vega-Lite v5 specification."""
    rows = _sanitize_rows(spec.data)
    if not rows:
        return _empty_spec(spec)

    subtitle_parts = [p for p in (spec.subtitle, f"As of {spec.as_of_date}" if spec.as_of_date else "") if p]
    if spec.coverage_pct is not None:
        subtitle_parts.append(f"Coverage {spec.coverage_pct:.1f}%")
    subtitle_parts.append("Currency: EUR")
    title_block: dict[str, Any] = {"text": spec.title, "subtitle": " · ".join(subtitle_parts)}

    if spec.chart_type == "pareto":
        pareto_data = _pareto_rows(rows, spec.y_field)
        x_title = spec.x_label or spec.x_field
        y_title = spec.y_label or (f"{spec.y_field} ({spec.unit})" if spec.unit else spec.y_field)
        return {
            "$schema": _VEGA_LITE_SCHEMA,
            "width": 640,
            "height": 340,
            "title": title_block,
            "data": {"values": pareto_data},
            "layer": [
                {
                    "mark": {"type": "bar", "color": "#0f766e"},
                    "encoding": {
                        "x": {"field": spec.x_field, "type": "nominal", "sort": None, "title": x_title},
                        "y": {"field": spec.y_field, "type": "quantitative", "title": y_title},
                    },
                },
                {
                    "mark": {"type": "line", "point": True, "color": "#dc2626", "strokeWidth": 2},
                    "encoding": {
                        "x": {"field": spec.x_field, "type": "nominal", "sort": None},
                        "y": {
                            "field": "cumulative_pct",
                            "type": "quantitative",
                            "scale": {"domain": [0, 100]},
                            "title": "Cumulative %",
                        },
                    },
                },
            ],
            "resolve": {"scale": {"y": "independent"}},
        }

    mark, encoding = _encoding_for_standard(spec)
    return {
        "$schema": _VEGA_LITE_SCHEMA,
        "width": 640,
        "height": 340,
        "title": title_block,
        "data": {"values": rows},
        "mark": mark,
        "encoding": encoding,
    }


def _canonicalize_svg_ids(svg: str) -> str:
    import re

    mapping: dict[tuple[str, str], str] = {}
    counts: dict[str, int] = {}

    def _repl(match: re.Match[str]) -> str:
        prefix, kind, num = match.group(1), match.group(2), match.group(3)
        key = (kind, num)
        if key not in mapping:
            counts[kind] = counts.get(kind, 0) + 1
            mapping[key] = str(counts[kind])
        return f"{prefix}{kind}{mapping[key]}"

    return re.sub(r'(id="|#)(clip|gradient_)(\d+)', _repl, svg)


def render_svg(spec: ChartSpec) -> str:
    """Render a ``ChartSpec`` to deterministic, XML-valid SVG via ``vl-convert-python``."""
    return _canonicalize_svg_ids(str(vlc.vegalite_to_svg(to_vegalite_spec(spec))))


def render_png(spec: ChartSpec, *, scale: float = 2.0) -> bytes:
    """Render a ``ChartSpec`` to PNG bytes via ``vl-convert-python``."""
    return bytes(vlc.vegalite_to_png(to_vegalite_spec(spec), scale=scale))


def render_json(spec: ChartSpec) -> dict[str, Any]:
    """Return the canonical EUR-only JSON payload containing ``chart_spec`` and ``vega_lite`` (zero '$' symbols, R5)."""
    vl = {k: v for k, v in to_vegalite_spec(spec).items() if k != "$schema"}
    return {
        "chart_spec": spec.model_dump(mode="json"),
        "vega_lite": vl,
    }
