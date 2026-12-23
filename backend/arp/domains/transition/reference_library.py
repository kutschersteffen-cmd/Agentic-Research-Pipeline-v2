"""Institutional Reference Library, Crosswalk & Official EU Taxonomy Catalog.

Static curated catalogs bundled under ``backend/arp/domains/transition/data/``:
- 7 sustainable-finance standards (TPI, TPT, TCFD, TNFD, SBTN, EU_TAX, EuGBS_ICMA)
- 127 enriched indicators with per-indicator methodology, scoring criteria & crosswalks
- 7 on-demand Standard Overview & Core Definitions guides
- 242 official European Commission DG FISMA EU Taxonomy Activity x Objective records
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from arp.domains.transition.store import NotFound
from arp.schemas.datapoints import CheckConfig, DataPointSchema, FieldDataType, FieldDefinition

_DATA_DIR = Path(__file__).resolve().parent / "data"


class ReferenceFramework(BaseModel):
    id: str
    name: str
    short: str
    body: str
    jurisdiction: str
    status: str
    domain: str
    version: str
    docTitle: str = ""
    docUrl: str = ""
    structure: str = ""
    summary: str = ""
    crosswalks: list[str] = Field(default_factory=list)
    aggregationRule: str = ""
    evidencePolicy: str = ""
    methodologySummary: str = ""


class ReferenceIndicator(BaseModel):
    code: str
    fw: str
    domain: str
    pillar: str
    key: str
    name: str
    type: str
    unit: str = ""
    passOp: str = "=="
    passValue: Any = True
    mandatory: bool = False
    formula: str = ""
    mapsTo: str = ""
    assessmentQuestion: str = ""
    scoringCriteria: str = ""
    levelGate: str = ""
    evidenceSources: str = ""
    edgeCases: str = ""
    regulatoryRefs: str = ""
    min: float | None = None
    max: float | None = None
    best: float | None = None
    worst: float | None = None
    direction: str | None = None
    enumValues: list[str] | None = None
    enumScores: dict[str, float] | None = None


class StandardGuide(BaseModel):
    title: str
    anchor: str
    overview: str
    concepts: list[tuple[str, str]]
    workflow: list[str]
    pitfalls: list[str]


class ReferenceLibraryResponse(BaseModel):
    frameworks: list[ReferenceFramework]
    indicators: list[ReferenceIndicator]
    guides: dict[str, StandardGuide]
    total_frameworks: int
    total_indicators: int


class CrosswalkEdge(BaseModel):
    source_code: str
    source_fw: str
    source_name: str
    target_ref: str
    pillar: str
    domain: str


class CrosswalkResponse(BaseModel):
    edges: list[CrosswalkEdge]
    total: int


class EuTaxonomyActivity(BaseModel):
    id: int
    actId: int
    name: str
    sector: str
    obj: str
    objName: str
    nace: list[str] = Field(default_factory=list)
    actType: str = ""
    desc: str = ""
    tsc: str = ""
    dnsh: dict[str, str] = Field(default_factory=dict)


class EuTaxonomyListResponse(BaseModel):
    activities: list[EuTaxonomyActivity]
    total: int
    objectives: list[str]
    sectors: list[str]


class SchemaDraftField(BaseModel):
    field_id: str
    name: str
    description: str
    data_type: str
    unit: str | None = None
    extraction_instructions: str = ""
    seed_keywords: list[str] = Field(default_factory=list)
    esrs_refs: list[str] = Field(default_factory=list)
    derived_rule: dict[str, Any] | None = None
    status: str = "draft"


class EuTaxonomySchemaDraftResponse(BaseModel):
    schema_id: str
    name: str
    description: str
    version: int = 1
    release_flag: str = "draft"
    activity_id: int
    objective: str
    sector: str
    nace_codes: list[str]
    fields: list[SchemaDraftField]


@lru_cache(maxsize=1)
def _load_reference_bundle() -> tuple[
    list[ReferenceFramework],
    list[ReferenceIndicator],
    dict[str, StandardGuide],
]:
    raw = json.loads((_DATA_DIR / "reference_catalog.json").read_text(encoding="utf-8"))
    frameworks = [ReferenceFramework.model_validate(item) for item in raw["frameworks"]]
    indicators = [ReferenceIndicator.model_validate(item) for item in raw["indicators"]]
    guides = {k: StandardGuide.model_validate(v) for k, v in raw["guides"].items()}
    return frameworks, indicators, guides


@lru_cache(maxsize=1)
def _load_eu_taxonomy() -> list[EuTaxonomyActivity]:
    raw = json.loads((_DATA_DIR / "eu_taxonomy_activities.json").read_text(encoding="utf-8"))
    return [EuTaxonomyActivity.model_validate(item) for item in raw]


def _matches_indicator(ind: ReferenceIndicator, framework: str | None, domain: str | None, q: str) -> bool:
    if framework and framework != "All" and ind.fw != framework:
        return False
    if domain and domain != "All" and ind.domain.lower() != domain.lower():
        return False
    if not q:
        return True
    haystack = " ".join([ind.code, ind.name, ind.pillar, ind.formula, ind.scoringCriteria, ind.mapsTo]).lower()
    return q in haystack


def get_reference_library(
    framework: str | None = None,
    domain: str | None = None,
    q: str | None = None,
) -> ReferenceLibraryResponse:
    frameworks, indicators, guides = _load_reference_bundle()
    needle = (q or "").strip().lower()
    filtered_inds = [ind for ind in indicators if _matches_indicator(ind, framework, domain, needle)]
    filtered_fws = [
        fw
        for fw in frameworks
        if (not framework or framework == "All" or fw.id == framework)
        and (not domain or domain == "All" or fw.domain.lower() == domain.lower())
    ]
    return ReferenceLibraryResponse(
        frameworks=filtered_fws,
        indicators=filtered_inds,
        guides=guides,
        total_frameworks=len(filtered_fws),
        total_indicators=len(filtered_inds),
    )


_NO_UNIT = {"bool", "level", "pathway"}  # what the catalog writes as the unit of a yes/no or a choice


def _indicator_type(ind: ReferenceIndicator) -> FieldDataType:
    if ind.type == "number" and ind.unit == "%":
        return FieldDataType.PERCENTAGE
    return FieldDataType(ind.type)  # boolean, enum, number


def _indicator_field(ind: ReferenceIndicator, prefix: str) -> FieldDefinition:
    lines = [ind.formula, ind.evidenceSources and f"Where to look: {ind.evidenceSources}", ind.edgeCases and f"Watch out: {ind.edgeCases}"]
    return FieldDefinition(
        field_id=f"{prefix}_{ind.key}", name=ind.name, description=ind.assessmentQuestion, data_type=_indicator_type(ind),
        unit=None if ind.unit in _NO_UNIT else ind.unit or None, allowed_values=ind.enumValues,
        extraction_instructions="\n".join(line for line in lines if line), check_config=CheckConfig(min_value=ind.min, max_value=ind.max),
    )


def build_indicator_schema(schema_id: str, name: str, prefix: str, keys: list[str]) -> DataPointSchema:
    """An unregistered schema with one field per indicator, its id `<prefix>_<key>`, in the order of `keys`. NotFound names a
    key the library does not have."""
    _, indicators, _ = _load_reference_bundle()
    by_key = {ind.key: ind for ind in indicators}
    for key in keys:
        if key not in by_key:
            raise NotFound(f"Unknown indicator: {key}.")
    fields = [_indicator_field(by_key[key], prefix) for key in dict.fromkeys(keys)]
    return DataPointSchema(schema_id=schema_id, name=name, description="Indicators from the Reference Library.", fields=fields)


def get_crosswalk(framework: str | None = None) -> CrosswalkResponse:
    _, indicators, _ = _load_reference_bundle()
    edges: list[CrosswalkEdge] = []
    for ind in indicators:
        if framework and framework != "All" and ind.fw != framework:
            continue
        if not ind.mapsTo:
            continue
        for target in (part.strip() for part in ind.mapsTo.split(",") if part.strip()):
            edges.append(
                CrosswalkEdge(
                    source_code=ind.code,
                    source_fw=ind.fw,
                    source_name=ind.name,
                    target_ref=target,
                    pillar=ind.pillar,
                    domain=ind.domain,
                )
            )
    return CrosswalkResponse(edges=edges, total=len(edges))


def _matches_eu_activity(
    act: EuTaxonomyActivity,
    objective: str | None,
    sector: str | None,
    nace: str | None,
    q: str,
) -> bool:
    if objective and objective != "All" and act.obj != objective:
        return False
    if sector and sector != "All" and act.sector != sector:
        return False
    if nace:
        nace_u = nace.strip().upper()
        if not any(nace_u in code.upper() for code in act.nace):
            return False
    if not q:
        return True
    haystack = " ".join([act.name, act.sector, act.objName, " ".join(act.nace), act.desc[:400]]).lower()
    return q in haystack


def list_eu_taxonomy_activities(
    objective: str | None = None,
    sector: str | None = None,
    nace: str | None = None,
    q: str | None = None,
) -> EuTaxonomyListResponse:
    all_acts = _load_eu_taxonomy()
    needle = (q or "").strip().lower()
    matched = [a for a in all_acts if _matches_eu_activity(a, objective, sector, nace, needle)]
    objectives = sorted({a.obj for a in all_acts})
    sectors = sorted({a.sector for a in all_acts})
    return EuTaxonomyListResponse(
        activities=matched,
        total=len(matched),
        objectives=objectives,
        sectors=sectors,
    )


def _slug(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return cleaned[:42] or "activity"


def _excerpt(text: str, limit: int = 240) -> str:
    compact = re.sub(r"\s+", " ", text or "").strip()
    return compact if len(compact) <= limit else compact[: limit - 1] + "…"


def build_eu_taxonomy_schema_draft(activity_id: int) -> EuTaxonomySchemaDraftResponse:
    act = next((a for a in _load_eu_taxonomy() if a.id == activity_id), None)
    if act is None:
        raise NotFound(f"EU Taxonomy activity {activity_id} not found")

    slug = f"eutax_{act.obj.lower()}_{act.id}_{_slug(act.name)}"
    gate_ids = [f"{slug}_eligible", f"{slug}_sc_tsc"]
    fields: list[SchemaDraftField] = [
        SchemaDraftField(
            field_id=f"{slug}_eligible",
            name="Taxonomy-Eligible Activity Confirmed",
            description=f"Confirm issuer conducts {act.name} ({act.objName}) within Delegated Act scope.",
            data_type="boolean",
            extraction_instructions=f"Check legal activity scope: {_excerpt(act.desc, 260)}",
            seed_keywords=[act.name, act.sector, *act.nace[:4]],
            esrs_refs=["EU-TAX-Art8"],
        ),
        SchemaDraftField(
            field_id=f"{slug}_turnover_pct",
            name="Taxonomy-Eligible Turnover Share (%)",
            description="Share of net turnover derived from this EU Taxonomy activity.",
            data_type="percentage",
            unit="%",
            extraction_instructions="Extract audited EU Taxonomy Art. 8 turnover table row for this activity.",
            seed_keywords=["Taxonomy-eligible turnover", act.name],
            esrs_refs=["EU-TAX-Art8-Turnover"],
        ),
        SchemaDraftField(
            field_id=f"{slug}_capex_pct",
            name="Taxonomy-Aligned CapEx Share (%)",
            description="Share of CapEx (including 5-year CapEx plan) aligned with this activity.",
            data_type="percentage",
            unit="%",
            extraction_instructions="Extract audited EU Taxonomy Art. 8 CapEx table row for this activity.",
            seed_keywords=["Taxonomy-aligned CapEx", act.name],
            esrs_refs=["EU-TAX-Art8-CapEx"],
        ),
        SchemaDraftField(
            field_id=f"{slug}_sc_tsc",
            name=f"Substantial Contribution TSC ({act.obj})",
            description=f"Activity satisfies quantitative Technical Screening Criteria for {act.objName}.",
            data_type="boolean",
            extraction_instructions=f"Verify Substantial Contribution TSC: {_excerpt(act.tsc, 320)}",
            seed_keywords=["Substantial Contribution", act.objName, "Technical Screening Criteria"],
            esrs_refs=[f"EU-TAX-SC-{act.obj}"],
        ),
    ]

    for dnsh_obj, dnsh_text in act.dnsh.items():
        if not dnsh_text:
            continue
        fid = f"{slug}_dnsh_{dnsh_obj.lower()}"
        gate_ids.append(fid)
        fields.append(
            SchemaDraftField(
                field_id=fid,
                name=f"DNSH Gate — {dnsh_obj}",
                description=f"Do No Significant Harm compliance for objective {dnsh_obj}.",
                data_type="boolean",
                extraction_instructions=f"Verify DNSH ({dnsh_obj}): {_excerpt(dnsh_text, 260)}",
                seed_keywords=["DNSH", dnsh_obj, "Do No Significant Harm"],
                esrs_refs=[f"EU-TAX-Art17-DNSH-{dnsh_obj}"],
            )
        )

    ms_id = f"{slug}_min_safeguards"
    gate_ids.append(ms_id)
    fields.append(
        SchemaDraftField(
            field_id=ms_id,
            name="Minimum Safeguards (Art. 18)",
            description="Entity-level OECD Guidelines, UNGPs, ILO Core Conventions, tax & anti-bribery compliance.",
            data_type="boolean",
            extraction_instructions="Confirm issuer passes Art. 18 Minimum Safeguards with no unresolved severe controversies.",
            seed_keywords=["Minimum Safeguards", "Article 18", "OECD", "UNGPs"],
            esrs_refs=["EU-TAX-Art18"],
        )
    )
    fields.append(
        SchemaDraftField(
            field_id=f"{slug}_aligned",
            name="Taxonomy-Aligned Verdict (Deterministic Gate)",
            description="True only when Eligible, Substantial Contribution TSC, all DNSH gates, and Minimum Safeguards pass.",
            data_type="boolean",
            extraction_instructions="Deterministic derived rule — no LLM extraction call required.",
            esrs_refs=["EU-TAX-Art3"],
            derived_rule={"all_of": gate_ids},
        )
    )

    return EuTaxonomySchemaDraftResponse(
        schema_id=f"sch_{slug}",
        name=f"EU Taxonomy · {act.obj} · {act.name}",
        description=f"Official DG FISMA extraction schema draft for {act.name} ({act.sector} · {act.objName}).",
        activity_id=act.id,
        objective=act.obj,
        sector=act.sector,
        nace_codes=act.nace,
        fields=fields,
    )
