"""Tests for Design Studio Reference Library, Crosswalk & EU Taxonomy endpoints (PR 1)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api.routers.design_studio import router as design_studio_router
from arp.domains.transition.reference_library import (
    build_eu_taxonomy_schema_draft,
    get_crosswalk,
    get_reference_library,
    list_eu_taxonomy_activities,
)
from arp.domains.transition.store import NotFound


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(design_studio_router)
    return TestClient(app)


def test_reference_library_catalog_completeness() -> None:
    res = get_reference_library()
    assert res.total_frameworks == 7
    assert res.total_indicators == 127
    assert set(res.guides.keys()) == {"EU_TAX", "TPI", "TPT", "TCFD", "TNFD", "SBTN", "EuGBS_ICMA"}
    tpi = get_reference_library(framework="TPI")
    assert tpi.total_frameworks == 1
    assert tpi.total_indicators == 25
    assert all(ind.fw == "TPI" for ind in tpi.indicators)


def test_reference_library_search_and_crosswalk() -> None:
    res = get_reference_library(q="scope 3")
    assert res.total_indicators > 0
    cw = get_crosswalk(framework="TPT")
    assert cw.total > 0
    assert all(edge.source_fw == "TPT" for edge in cw.edges)


def test_eu_taxonomy_catalog_and_filters() -> None:
    res = list_eu_taxonomy_activities()
    assert res.total == 242
    assert set(res.objectives) == {"BIO", "CCA", "CCM", "CE", "PPC", "WTR"}
    ccm = list_eu_taxonomy_activities(objective="CCM")
    assert ccm.total == 101
    nace_filtered = list_eu_taxonomy_activities(nace="D35")
    assert nace_filtered.total > 0
    assert all(any("D35" in c.upper() for c in a.nace) for a in nace_filtered.activities)


def test_eu_taxonomy_schema_draft_deterministic_gate() -> None:
    first = list_eu_taxonomy_activities().activities[0]
    draft = build_eu_taxonomy_schema_draft(first.id)
    assert draft.schema_id.startswith("sch_eutax_")
    assert draft.activity_id == first.id
    aligned = draft.fields[-1]
    assert aligned.derived_rule is not None
    assert "all_of" in aligned.derived_rule
    assert len(aligned.derived_rule["all_of"]) >= 3
    with pytest.raises(NotFound):
        build_eu_taxonomy_schema_draft(999999)


def test_design_studio_reference_library_http_routes() -> None:
    client = _client()
    r1 = client.get("/api/design-studio/reference-library")
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["total_frameworks"] == 7
    assert body1["total_indicators"] == 127

    r2 = client.get("/api/design-studio/reference-library/crosswalk?framework=TCFD")
    assert r2.status_code == 200
    assert r2.json()["total"] > 0

    r3 = client.get("/api/design-studio/reference-library/eu-taxonomy?objective=CCM")
    assert r3.status_code == 200
    acts = r3.json()["activities"]
    assert len(acts) == 101

    r4 = client.post(f"/api/design-studio/reference-library/eu-taxonomy/{acts[0]['id']}/schema-draft")
    assert r4.status_code == 200
    draft = r4.json()
    assert draft["activity_id"] == acts[0]["id"]
    assert draft["fields"][-1]["derived_rule"]["all_of"]
