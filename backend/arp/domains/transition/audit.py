"""Evidence and action-barrier audit per company (spec Screen 4, D3, D13, D21).

Section A matches each decarbonisation lever to the live barrier ratings of its region and classifies it;
Section B lines up every active plan indicator with the company's value. Reads the project's live matrix and
indicators, so a ratified overlay shows up at once.
"""

from __future__ import annotations

from typing import Any

from arp.domains.transition.inputs import stored_inputs
from arp.domains.transition.overlays import barrier_matrix, indicators
from arp.domains.transition.store import NotFound

BARRIER_TYPES = {"Technology": "tech", "Regulation": "regulatory", "Demand & Economics": "demand"}  # D3
_RANK = {"L": 0, "M": 1, "H": 2}
_YES = {"YES", "Y", "TRUE", "1"}


def _lowest(matrix: dict, criteria: list[dict], sector: str | None, category: str, region: str | None) -> dict | None:
    """The lowest-rated live cell of `sector`'s `category` criteria in `region` (L < M < H)."""
    found = []
    for c in criteria:
        if c["sector"] == sector and c["category"] == category:
            rating = matrix.get(c["code"], {}).get(region or "", {}).get("rating")
            if rating in _RANK:
                found.append({"criterion_code": c["code"], "rating": rating})
    return min(found, key=lambda f: _RANK[f["rating"]]) if found else None


def _tech(matrix: dict, criteria: list[dict], lever: dict, sector: str | None, region: str | None) -> dict | None:
    code = lever.get("criterion_code")
    if not code:
        return _lowest(matrix, criteria, sector, "Technology", region)
    rating = matrix.get(code, {}).get(region or "", {}).get("rating")
    return {"criterion_code": code, "rating": rating} if rating in _RANK else None


def verdict(lever: dict, tech_rating: str | None) -> str:
    """D13, in order: unfunded or delayed, then the Tech barrier rating."""
    allocated, needed = lever.get("capex_allocated"), lever.get("capex_needed")
    unfunded = allocated is not None and bool(needed) and allocated / needed < 1.0
    if lever.get("status") == "Delayed" or unfunded:
        return "unfunded_delayed"
    if tech_rating in ("M", "L"):
        return "tech_barrier_dependent"
    return "credible" if tech_rating == "H" else "no_barrier_match"


def abatement_on_l_or_m_tech(levers: list[dict]) -> float | None:
    """D13: share of promised abatement whose matched Tech barrier is `M` or `L`; None without levers."""
    if not levers:
        return None
    total = sum(lv.get("promised_abatement_share") or 0.0 for lv in levers)
    at_risk = sum(lv.get("promised_abatement_share") or 0.0 for lv in levers if lv["tech_rating"] in ("M", "L"))
    return round(at_risk / total * 100, 1) if total else 0.0


def _is_yes(value: Any) -> bool:
    return value is True or str(value).strip().upper() in _YES


def _rule_check(item: dict, values: dict) -> str | None:
    """`requires` rules only: a YES whose parent is not YES fails (the bundled presets' REQUIRES_YES meaning)."""
    requires = [r for r in item.get("rules") or [] if r.get("kind") == "requires"]
    if not requires or not _is_yes(values.get(item["id"])):
        return None
    return "pass" if all(_is_yes(values.get(r["field"])) for r in requires) else "fail"


def _section_b(items: list[dict], values: dict) -> list[dict]:
    rows = []
    for item in items:
        if not (item["has_bundled"] or item["status"] == "ratified"):
            continue  # an analyst-added indicator counts once ratified
        value = values.get(item["id"])
        missing = value is None or (isinstance(value, str) and value.strip().upper() == "N/A")
        rows.append({"id": item["id"], "identifier": item.get("identifier"), "category": item.get("category"),
                     "classification": item.get("classification"), "value": value,
                     "review_status": "missing" if missing else "analyst_assessment",
                     "rule_check": None if missing else _rule_check(item, values)})
    return rows


def company_audit(project_id: str, ref: str, inputs: dict, matrix: dict | None = None,
                  items: list[dict] | None = None) -> dict:
    """The audit of one company from its stored inputs; `matrix` and `items` (the project's indicators) let a
    caller audit many companies on one read of each."""
    matrix = matrix if matrix is not None else barrier_matrix(project_id)
    items = items if items is not None else indicators(project_id)
    cells = matrix["cells"]
    criteria = [c for c in matrix["criteria"] if c["status"] != "proposed"]
    sector, home = inputs.get("sector"), inputs.get("region")
    levers = []
    for lever in inputs.get("levers") or []:
        region = lever.get("region") or home
        tech = _tech(cells, criteria, lever, sector, region)
        barriers = {"tech": tech, "regulatory": _lowest(cells, criteria, sector, "Regulation", region),
                    "demand": _lowest(cells, criteria, sector, "Demand & Economics", region)}
        allocated, needed = lever.get("capex_allocated"), lever.get("capex_needed")
        rating = tech["rating"] if tech else None
        levers.append({**lever, "region": region, "barriers": barriers, "tech_rating": rating,
                       "funding_ratio": round(allocated / needed, 3) if allocated is not None and needed else None,
                       "verdict": verdict(lever, rating)})
    return {"issuer_ref": ref, "company": inputs.get("company") or ref, "sector": sector, "region": home,
            "levers": levers, "abatement_on_l_or_m_tech_pct": abatement_on_l_or_m_tech(levers),
            "indicators": _section_b(items, inputs.get("indicators") or {})}


def evidence_audit(project_id: str, ref: str) -> dict:
    inputs = stored_inputs(project_id).get(ref)
    if inputs is None:
        raise NotFound(f"unknown company {ref}")
    return company_audit(project_id, ref, inputs)
