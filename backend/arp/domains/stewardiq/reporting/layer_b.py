"""Layer B: the deterministic stewardship narrative built from the external ledger (spec D4 to D8)."""

from __future__ import annotations

import re
from typing import Any, Literal

from arp.domains.stewardiq.reporting.layer_a import is_held, ledger, level_from_rule
from arp.stewardship.style import check as style_check

Framework = Literal["fir_voice", "uksc", "srd2", "sfdr"]
TITLES: dict[str, str] = {
    "fir_voice": "FIR VOICE Stewardship Outcome Brief",
    "uksc": "UK Stewardship Code Reporting Narrative",
    "srd2": "SRD II Engagement Disclosure",
    "sfdr": "SFDR Principal Adverse Impact Stewardship Brief",
}
DEFAULT_TOGGLES: dict[str, bool] = {"engagement": True, "voting": True, "evidence_triad": True, "anonymise": False}
HELD_TEXT = "Held pending four-eyes validation"
NO_ROWS = "- No reportable engagements."


def _engagement(rows: list[dict[str, Any]]) -> str:
    lines = ["## Engagement objectives"]
    for r in rows:
        level = r.get("reportable_influence_level")
        lines.append(
            f"- {r.get('issuer_name')}: {r.get('objective_description') or 'Engagement objective'} "
            f"({r.get('derived_voice_category')}, level {'withheld' if level is None else level}, "
            f"gate: {r.get('reporting_gate_status')})."
        )
    return "\n".join(lines if rows else [*lines, NO_ROWS])


def _voting(rows: list[dict[str, Any]]) -> str:
    total = sum(int(r.get("linked_votes_count") or 0) for r in rows)
    against = sum(int(r.get("votes_against_mgmt") or 0) for r in rows)
    return f"## Proxy voting\nLinked resolutions: {total} ({against} against management)."


def _triad(rows: list[dict[str, Any]]) -> str:
    lines = ["## Evidence triad"]
    for r in rows:
        level = r.get("reportable_influence_level")
        if level is not None and (r.get("assessment_id") is None or level_from_rule(r)):  # completed from the rule
            stored = [str(r.get(k) or "").rstrip(".") for k in ("triad_investor_outputs", "triad_verifiable_outcomes", "external_confounders")]
            vals = [v or "Not recorded" for v in stored] + [str(r.get("influence_rationale") or "").rstrip(".")]
        elif is_held(r):
            vals = [HELD_TEXT] * 4
        elif r.get("assessment_id") is None or level is None:  # a stored assessment of a goal without a level is not in the file
            vals = ["Not yet assessed"] * 4
        else:
            keys = ("triad_investor_outputs", "triad_verifiable_outcomes", "external_confounders", "influence_rationale")
            vals = [str(r.get(k) or "").rstrip(".") for k in keys]
        lines.append(
            f"- {r.get('issuer_name')}: outputs: {vals[0]}; outcomes: {vals[1]}; "
            f"confounders: {vals[2]}; rationale: {vals[3]}."
        )
    return "\n".join(lines if rows else [*lines, NO_ROWS])


def anonymise(markdown: str, rows: list[dict[str, Any]]) -> str:
    """Issuer A, B, ... by first appearance of each company; replaces name, LEI and ISIN (spec D7)."""
    order: list[str] = []
    tokens: dict[str, set[str]] = {}
    for r in rows:
        key = str(r.get("company_id") or r.get("issuer_name"))
        if key not in tokens:
            order.append(key)
            tokens[key] = set()
        tokens[key].update(str(r[k]).strip() for k in ("issuer_name", "lei", "isin") if r.get(k) and str(r[k]).strip())
    pairs = []
    for idx, key in enumerate(order):
        label = f"Issuer {chr(65 + idx)}" if idx < 26 else f"Issuer {idx + 1}"
        pairs += [(tok, label) for tok in tokens[key]]
    for tok, label in sorted(pairs, key=lambda p: len(p[0]), reverse=True):
        markdown = re.sub(re.escape(tok), label, markdown, flags=re.IGNORECASE)
    return markdown


def build_markdown(rows: list[dict[str, Any]], framework: str, toggles: dict[str, bool]) -> str:
    held = sum(1 for r in rows if is_held(r))
    parts = [f"# {TITLES[framework]}", f"Records: {len(rows)} · Held pending validation: {held}"]
    if toggles["engagement"]:
        parts.append(_engagement(rows))
    if toggles["voting"]:
        parts.append(_voting(rows))
    if toggles["evidence_triad"]:
        parts.append(_triad(rows))
    markdown = "\n\n".join(parts)
    return anonymise(markdown, rows) if toggles["anonymise"] else markdown


def e8(markdown: str, blocklist: dict) -> tuple[str, list[dict]]:
    flags = style_check(markdown, blocklist)
    return ("flagged" if flags else "clean"), flags


def generate(dsn: str, framework: str, toggles: dict[str, bool], blocklist: dict) -> dict[str, Any]:
    rows = ledger(dsn, "external")["rows"]
    merged = {**DEFAULT_TOGGLES, **toggles}
    markdown = build_markdown(rows, framework, merged)
    status, flags = e8(markdown, blocklist)
    return {
        "framework": framework,
        "toggles": merged,
        "markdown": markdown,
        "row_count": len(rows),
        "masked_l3_count": sum(1 for r in rows if is_held(r)),
        "e8_status": status,
        "e8_flags": flags,
    }
