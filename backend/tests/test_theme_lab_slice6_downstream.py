"""Slice 6 downstream integration tests: deduplicated portfolio concentration (AC-10) & StewardIQ cohort (AC-24)."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api.routers.rd_lab_workspace import get_workspace_store, router
from arp.domains.rd_lab.public import (
    CohortRow,
    PortfolioConcentrationRequest,
    PortfolioHolding,
    StewardshipCohortRequest,
    ThemeCompanyExposure,
    ThemeWorkspace,
    ThemeWorkspaceStore,
    build_stewardship_cohort,
    compute_portfolio_concentration,
)


@dataclass
class _MemDoc:
    doc_id: str
    data: dict
    version: int = 1


@dataclass
class _MemRepo:
    docs: dict[str, _MemDoc] = field(default_factory=dict)

    def get(self, doc_id: str) -> _MemDoc | None:
        return self.docs.get(doc_id)

    def put(self, doc_id: str, data: dict, *, expected_version: int | None = None) -> _MemDoc:
        existing = self.docs.get(doc_id)
        cur = existing.version if existing else 0
        if expected_version is not None and expected_version != cur:
            raise AssertionError("conflict")
        doc = _MemDoc(doc_id=doc_id, data=dict(data), version=cur + 1)
        self.docs[doc_id] = doc
        return doc


def test_portfolio_concentration_deduplicates_overlapping_issuers_and_preserves_unquantified():
    req = PortfolioConcentrationRequest(
        portfolio_name="EU Art. 9 Transition",
        holdings=[
            PortfolioHolding(company_id="siemens", name="Siemens Energy", weight_pct=8.0),
            PortfolioHolding(company_id="siemens", name="Siemens Energy", weight_pct=2.0),
            PortfolioHolding(company_id="nel", name="Nel ASA", weight_pct=5.0),
            PortfolioHolding(company_id="unmapped", name="Pending Utility", weight_pct=10.0),
            PortfolioHolding(company_id="nd_co", name="Opaque Industrial", weight_pct=4.0),
        ],
        theme_exposures=[
            ThemeCompanyExposure(theme_id="h2", theme_name="Clean Hydrogen", company_id="siemens", exposure_pct=60.0),
            ThemeCompanyExposure(theme_id="grid", theme_name="Grid Modernization", company_id="siemens", exposure_pct=70.0),
            ThemeCompanyExposure(theme_id="h2", theme_name="Clean Hydrogen", company_id="nel", exposure_pct=95.0),
            ThemeCompanyExposure(
                theme_id="h2",
                theme_name="Clean Hydrogen",
                company_id="nd_co",
                exposure_pct=None,
                status="not_disclosed",
            ),
            # Ignored because company is not in portfolio holdings
            ThemeCompanyExposure(theme_id="h2", theme_name="Clean Hydrogen", company_id="outside", exposure_pct=100.0),
        ],
    )

    res = compute_portfolio_concentration(req)

    # Full denominator preserved: 10 + 5 + 10 + 4 = 29%
    assert res.total_portfolio_weight_pct == 29.0
    assert res.quantified_weight_pct == 15.0
    assert res.unquantified_weight_pct == 14.0

    # Raw sum counts Siemens Energy (10%) twice -> 10 + 5 + 10 = 25%
    assert res.raw_sum_holding_weight_pct == 25.0
    # Deduplicated counts Siemens Energy once -> 10 + 5 = 15%
    assert res.deduplicated_holding_weight_pct == 15.0

    # Raw rev-weighted: 10*(0.6+0.7) + 5*0.95 = 13.0 + 4.75 = 17.75
    assert res.raw_sum_revenue_weighted_pct == 17.75
    # Deduplicated rev-weighted caps Siemens combined exposure at 100%: 10*1.0 + 5*0.95 = 14.75
    assert res.deduplicated_revenue_weighted_pct == 14.75

    assert res.overlap_count == 1
    overlap = res.overlapping_issuers[0]
    assert overlap.company_id == "siemens"
    assert overlap.weight_pct == 10.0
    assert overlap.themes == ["Clean Hydrogen", "Grid Modernization"]
    assert overlap.raw_exposure_sum_pct == 130.0
    assert overlap.capped_exposure_pct == 100.0

    assert len(res.per_theme) == 2
    by_id = {t.theme_id: t for t in res.per_theme}
    assert by_id["h2"].matched_issuers == 2
    assert by_id["h2"].unquantified_weight_pct == 4.0
    assert by_id["grid"].matched_issuers == 1


def test_stewardship_cohort_excludes_not_yet_run_redacts_mnpi_and_exports_ac24_columns():
    ws = ThemeWorkspace(
        taxonomy_id="clean-hydrogen",
        taxonomy_version=2,
        lifecycle_state="ratified",
        ratified_by="approver-1",
        ratified_at="2026-12-19T10:00:00Z",
        mnpi_doc_ids=["doc-mnpi-9"],
    )
    rows = [
        CohortRow(
            company_id="c1",
            name="Nel ASA",
            isin="NO0010081235",
            lei="549300G1234567890123",
            status="verified",
            exposure="High",
            role="Pure Player",
            provenance="2025 Annual Report p.42",
            quote="95% electrolyser revenue",
            filing_url="https://filings.example/nel-2025.pdf",
        ),
        CohortRow(
            company_id="c2",
            name="Private Deal Co",
            isin="DE0000000002",
            lei="549300P1234567890123",
            status="verified",
            exposure="High",
            role="Diversified",
            provenance="IR Call Note",
            quote="Confidential pipeline figure",
            filing_url="https://internal.example/mnpi.pdf",
            source_doc_id="doc-mnpi-9",
        ),
        CohortRow(
            company_id="c3",
            name="Opaque Utility",
            isin="FR0000000003",
            lei="549300O1234567890123",
            status="not_disclosed",
            exposure="Not Disclosed",
            role="Diversified",
            provenance="2025 Filing",
            quote="Segment split not reported",
        ),
        CohortRow(
            company_id="c4",
            name="Unrun Issuer",
            isin="US0000000004",
            status="not_yet_run",
            exposure="Not Yet Run",
        ),
        CohortRow(
            company_id="c5",
            name="Failed Parse Co",
            isin="US0000000005",
            status="failed",
        ),
        CohortRow(
            company_id="c6",
            name="Low Exposure Co",
            isin="US0000000006",
            status="verified",
            exposure="Low",
        ),
    ]

    public_res = build_stewardship_cohort(
        ws,
        StewardshipCohortRequest(
            rows=rows,
            allowed_exposures=["High"],
            include_not_disclosed=True,
            audience="public",
        ),
    )

    assert public_res.excluded_not_yet_run == 1
    assert public_res.excluded_other == 2  # failed + Low
    assert public_res.redacted_count == 1
    assert [m.company_id for m in public_res.eligible] == ["c1", "c2", "c3"]

    # Verify MNPI row redacted on public audience
    c2 = next(m for m in public_res.eligible if m.company_id == "c2")
    assert c2.mnpi_redacted is True
    assert c2.quote == "[REDACTED — MNPI]"
    assert c2.filing_url == ""

    # Verify exact AC-24 CSV header & rows
    parsed = list(csv.reader(io.StringIO(public_res.csv)))
    assert parsed[0] == [
        "ISIN",
        "LEI",
        "taxonomy_id",
        "version",
        "ratified_at",
        "exposure",
        "role",
        "provenance",
        "quote",
        "filing_url",
    ]
    assert len(parsed) == 4
    assert parsed[1][0] == "NO0010081235"
    assert parsed[1][2] == "clean-hydrogen"
    assert parsed[1][3] == "2"
    assert parsed[1][4] == "2026-12-19T10:00:00Z"

    # Verify downstream handoff links
    assert public_res.handoff_links.steward_url == "#/steward?taxonomy_id=clean-hydrogen&version=2"
    assert public_res.handoff_links.drivers_url == "#/drivers?taxonomy_id=clean-hydrogen"
    assert public_res.handoff_links.agent_memo_url.startswith("#/agent?q=")

    # Internal audience keeps MNPI quote and can opt out of Not Disclosed
    internal_res = build_stewardship_cohort(
        ws,
        StewardshipCohortRequest(
            rows=rows,
            allowed_exposures=["High"],
            include_not_disclosed=False,
            audience="internal",
            campaign_name="H2 Engagement Q4",
        ),
    )
    assert internal_res.campaign_name == "H2 Engagement Q4"
    assert internal_res.redacted_count == 0
    assert [m.company_id for m in internal_res.eligible] == ["c1", "c2"]
    assert internal_res.eligible[1].quote == "Confidential pipeline figure"


def test_slice6_router_endpoints():
    repo = _MemRepo()
    store = ThemeWorkspaceStore(repo)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_workspace_store] = lambda: store
    client = TestClient(app)

    c_resp = client.post(
        "/api/rd-lab/portfolio-concentration",
        json={
            "portfolio_name": "Core Europe",
            "holdings": [{"company_id": "c1", "name": "Issuer A", "weight_pct": 6.0}],
            "theme_exposures": [
                {"theme_id": "t1", "theme_name": "Theme 1", "company_id": "c1", "exposure_pct": 50.0},
                {"theme_id": "t2", "theme_name": "Theme 2", "company_id": "c1", "exposure_pct": 40.0},
            ],
        },
    )
    assert c_resp.status_code == 200
    body = c_resp.json()
    assert body["deduplicated_holding_weight_pct"] == 6.0
    assert body["raw_sum_holding_weight_pct"] == 12.0
    assert body["overlap_count"] == 1

    s_resp = client.post(
        "/api/rd-lab/workspaces/h2/stewardship-cohort",
        json={
            "rows": [
                {"company_id": "c1", "isin": "DE1", "status": "verified", "exposure": "High", "role": "Pure Player"},
                {"company_id": "c2", "isin": "DE2", "status": "not_yet_run", "exposure": "Not Yet Run"},
            ],
            "audience": "public",
        },
    )
    assert s_resp.status_code == 200
    s_body = s_resp.json()
    assert len(s_body["eligible"]) == 1
    assert s_body["excluded_not_yet_run"] == 1
    assert "ISIN,LEI,taxonomy_id,version,ratified_at,exposure,role,provenance,quote,filing_url" in s_body["csv"]
