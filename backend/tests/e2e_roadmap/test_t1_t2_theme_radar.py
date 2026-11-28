"""Area 14 (Features 28 & 29 / PRs F8 & F13): Theme Radar Lineage/Burst, Action Strength & R&D Lab Nav/UI."""

from __future__ import annotations

import ast

import numpy as np
import pytest

from arp.db.postgres_schema import ensure_schema
from arp.schemas.emerging_themes import (
    ActionType,
    ExtractedTag,
    LineageEvent,
    LineageTransition,
    MentionSourceType,
    RawMention,
    TopicCluster,
)
from arp.storage.topic_store import TopicStateStore
from tests.e2e_roadmap.helpers import BACKEND_ROOT, extract_jsx_visible_text, read_frontend_text, read_openapi, run_node_ts


def _cluster(
    cid: str,
    label: str,
    count: int,
    *,
    period: str = "2026-W40",
    source_counts: dict[str, int] | None = None,
) -> TopicCluster:
    return TopicCluster(
        cluster_id=cid,
        period=period,
        representative_label=label,
        member_labels=[label],
        member_tag_ids=[f"t_{cid}"],
        mention_count=count,
        source_types=[MentionSourceType.GDELT, MentionSourceType.EDGAR_FTS],
        source_counts=source_counts or {"news": count},
    )


# ---------------------------------------------------------------------------
# Tier 1 — Happy Path (6 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier1
def test_t1_radar_empty_store_and_multi_period_lineage_burst_ordering(
    isolated_pg_schema, isolated_env, api_client, set_principal
):
    """GET /api/emerging-themes/radar returns empty shape on fresh store and ranks accelerating/rising/new/steady/cooling."""
    schema_dsn, _ = isolated_pg_schema
    ensure_schema(schema_dsn)
    set_principal("viewer", "vic", "Vic")

    empty = api_client.get("/api/emerging-themes/radar")
    assert empty.status_code == 200, empty.text
    assert empty.json() == {"periods": [], "themes": [], "companies": []}

    tstore = TopicStateStore(isolated_env["emerging_themes_state_dir"] / "topics", dsn=schema_dsn)
    # Seed 5 periods where theme A surges sharply at period 5, theme E is brand new at period 5
    for idx, period in enumerate(("2026-W40", "2026-W41", "2026-W42", "2026-W43")):
        tstore.save_period(
            period,
            [
                _cluster(f"a{idx}", "Solid-state batteries", 2, period=period, source_counts={"news": 2}),
                _cluster(f"bg{idx}", "Background topic", 98, period=period, source_counts={"news": 98}),
            ],
        )
        if idx > 0:
            tstore.save_lineage_events(
                period,
                [
                    LineageEvent(transition=LineageTransition.GROWTH, period=period, cluster_id=f"a{idx}", prior_cluster_ids=[f"a{idx - 1}"], overlap_score=0.9),
                    LineageEvent(transition=LineageTransition.GROWTH, period=period, cluster_id=f"bg{idx}", prior_cluster_ids=[f"bg{idx - 1}"], overlap_score=0.9),
                ],
            )
    tstore.save_period(
        "2026-W44",
        [
            _cluster("a4", "Solid-state batteries", 25, period="2026-W44", source_counts={"news": 10, "filings": 10, "regulators": 5}),
            _cluster("e4", "Quantum networking", 10, period="2026-W44", source_counts={"news": 5, "filings": 5}),
            _cluster("bg4", "Background topic", 65, period="2026-W44", source_counts={"news": 65}),
        ],
    )
    tstore.save_lineage_events(
        "2026-W44",
        [
            LineageEvent(transition=LineageTransition.GROWTH, period="2026-W44", cluster_id="a4", prior_cluster_ids=["a3"], overlap_score=0.9),
            LineageEvent(transition=LineageTransition.BIRTH, period="2026-W44", cluster_id="e4", prior_cluster_ids=[], overlap_score=0.0),
            LineageEvent(transition=LineageTransition.GROWTH, period="2026-W44", cluster_id="bg4", prior_cluster_ids=["bg3"], overlap_score=0.9),
        ],
    )

    r = api_client.get("/api/emerging-themes/radar")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["periods"] == ["2026-W40", "2026-W41", "2026-W42", "2026-W43", "2026-W44"]
    by_id = {t["radar_id"]: t for t in body["themes"]}
    assert by_id["a0"]["flag"] == "accelerating"
    assert by_id["e4"]["flag"] == "new"
    assert body["themes"][0]["radar_id"] == "a0"
    assert set(by_id["a0"]["source_mix"].keys()) == {"news", "filings", "regulators", "research", "jobs"}


@pytest.mark.tier1
def test_t1_radar_eligible_cluster_ids_includes_birth_and_accelerating_without_candidate(isolated_pg_schema, isolated_env):
    """eligible_cluster_ids returns BIRTH plus accelerating/rising themes that lack an existing candidate."""
    from arp.emerging_themes.radar import eligible_cluster_ids

    schema_dsn, _ = isolated_pg_schema
    ensure_schema(schema_dsn)
    tstore = TopicStateStore(isolated_env["emerging_themes_state_dir"] / "topics", dsn=schema_dsn)
    for idx, period in enumerate(("2026-W40", "2026-W41")):
        tstore.save_period(
            period,
            [
                _cluster(
                    f"a{idx}",
                    "Grid Storage",
                    2 if idx == 0 else 40,
                    period=period,
                    source_counts={"news": 20, "filings": 20} if idx else {"news": 2},
                ),
                _cluster(
                    f"b{idx}",
                    "Steady Topic",
                    98 if idx == 0 else 60,
                    period=period,
                    source_counts={"news": 60},
                ),
            ],
        )
    tstore.save_lineage_events(
        "2026-W41",
        [
            LineageEvent(transition=LineageTransition.GROWTH, period="2026-W41", cluster_id="a1", prior_cluster_ids=["a0"], overlap_score=0.9),
            LineageEvent(transition=LineageTransition.GROWTH, period="2026-W41", cluster_id="b1", prior_cluster_ids=["b0"], overlap_score=0.9),
        ],
    )
    eligible = eligible_cluster_ids(tstore, "2026-W41")
    assert "a1" in eligible
    assert "b1" not in eligible


@pytest.mark.tier1
def test_t1_radar_action_strength_tier_math_and_strongest_tag():
    """compute_action_strength computes exact clamped 0..100 score from grounded tags, independent sources, and capex delta."""
    from arp.emerging_themes.company_exposure import compute_action_strength, strongest_action_tag

    m1 = RawMention(mention_id="m1", source_type=MentionSourceType.GDELT, title="t1", text="x", url="https://a.com/1")
    m2 = RawMention(mention_id="m2", source_type=MentionSourceType.EDGAR_FTS, title="t2", text="x", url="https://sec.gov/2")
    mentions_by_id = {"m1": m1, "m2": m2}

    tags = [
        ExtractedTag(mention_id="m1", label="L", claim="Partnered", action_type=ActionType.PARTNERSHIP, quote="x", grounded=True),
        ExtractedTag(mention_id="m2", label="L", claim="Capex $2B", action_type=ActionType.CAPEX, quote="x", grounded=True),
    ]
    best = strongest_action_tag(tags)
    assert best is not None and best.action_type == ActionType.CAPEX
    # base 60 + 6 * 2 independent sources = 72; +10 capex increase = 82; -10 decrease = 62
    assert compute_action_strength(tags, mentions_by_id, None) == 72
    assert compute_action_strength(tags, mentions_by_id, 15.0) == 82
    assert compute_action_strength(tags, mentions_by_id, -5.0) == 62


@pytest.mark.tier1
def test_t1_radar_canonical_text_clustering_populates_source_counts(monkeypatch):
    """arp/text_clustering.py::cluster_tags populates TopicCluster.source_counts mapped via SIGNAL_SOURCE_TYPE."""
    from arp import text_clustering
    from arp.retrieval import embeddings

    # Build 2 clearly separated clusters (6 tags each) with mixed GDELT (news) and EDGAR_FTS (filings) mentions
    tags: list[ExtractedTag] = []
    mentions_by_id: dict[str, RawMention] = {}
    for idx in range(6):
        mid = f"m_a_{idx}"
        stype = MentionSourceType.GDELT if idx < 4 else MentionSourceType.EDGAR_FTS
        mentions_by_id[mid] = RawMention(
            mention_id=mid, source_type=stype, title=f"Liquid cooling {idx}", text="AI liquid cooling", url=f"https://a.ex/{idx}"
        )
        tags.append(ExtractedTag(mention_id=mid, label="AI liquid cooling", claim="Direct liquid cooling racks", quote="x", grounded=True))
    for idx in range(6):
        mid = f"m_b_{idx}"
        stype = MentionSourceType.REGULATORY_RSS if idx < 3 else MentionSourceType.GDELT
        mentions_by_id[mid] = RawMention(
            mention_id=mid, source_type=stype, title=f"Grid tariff {idx}", text="Grid tariff update", url=f"https://b.ex/{idx}"
        )
        tags.append(ExtractedTag(mention_id=mid, label="Grid tariff reform", claim="Interconnection queue rule", quote="y", grounded=True))

    def fake_embed(texts, **_kw):
        vecs = []
        for idx, t in enumerate(texts):
            if "cooling" in t.lower():
                vecs.append([1.0, 0.01 * (idx % 6), 0.0, 0.0])
            else:
                vecs.append([0.0, 0.0, 1.0, 0.01 * (idx % 6)])
        return np.array(vecs, dtype=np.float32)

    monkeypatch.setattr(embeddings, "embed_texts", fake_embed)
    clusters = text_clustering.cluster_tags(
        tags, mentions_by_id, {}, "2026-W44", min_cluster_size=3, stability_reruns=0
    )
    assert len(clusters) >= 1
    assert all(isinstance(c.source_counts, dict) and sum(c.source_counts.values()) == c.mention_count for c in clusters)
    all_keys = {k for c in clusters for k in c.source_counts}
    assert all_keys <= {"news", "filings", "regulators", "research", "jobs"}
    assert "news" in all_keys and ("filings" in all_keys or "regulators" in all_keys)


@pytest.mark.tier1
def test_t1_radar_frontend_nav_and_renames_follow_v2_amended_spec():
    """Node/TS execution verifies amended R&D Lab nav (Theme Radar, Theme Builder, Dossiers, no retired screens)."""
    out = run_node_ts(
        'import { WORKSPACES } from "./src/lib/processes.ts";'
        'import { HUBS } from "./src/lib/nav.ts";'
        'const rd = WORKSPACES.find((w) => w.id === "rdLab");'
        "console.log(JSON.stringify({ row: rd.row, more: rd.more, screens: rd.screens, hubLabels: HUBS.map((h) => h.label) }));"
    )
    assert out["row"] == ["#/emergingThemes", "#/theme"]
    assert out["more"] == ["#/themes", "#/designStrategy", "#/taxonomy", "#/valueChain"]
    screen_map = dict(out["screens"])
    assert screen_map["#/emergingThemes"] == "Theme Radar"
    assert screen_map["#/theme"] == "Theme Builder"
    assert screen_map["#/themes"] == "Dossiers"
    assert "Themes" not in out["hubLabels"]
    all_hrefs = set(out["row"]) | set(out["more"]) | set(screen_map.keys())
    for retired in ("#/decision", "#/index", "#/strategyReplication", "#/signals"):
        assert retired not in all_hrefs


@pytest.mark.tier1
def test_t1_radar_frontend_detector_process_hub_and_openapi_contracts():
    """OpenAPI exposes /api/emerging-themes/radar; UI has Theme Radar, Radar health, and R&D Lab Overview cards."""
    openapi = read_openapi()
    assert "/api/emerging-themes/radar" in openapi["paths"]

    det = read_frontend_text("src/pages/EmergingThemesDetector.tsx")
    hub = read_frontend_text("src/pages/ProcessHub.tsx")
    assert "Theme Radar" in det
    assert "Themes on the radar" in det
    assert "Radar health" in det
    assert "Daily light scan: fetch and store new items, no clustering" in det
    assert "What is gaining momentum" in hub
    assert "Who is putting money behind the rising themes" in hub


# ---------------------------------------------------------------------------
# Tier 2 — Boundary & Negative Checks (6 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier2
def test_t2_radar_split_tiebreak_and_merge_absorbs_smaller_prior(isolated_pg_schema, isolated_env, api_client, set_principal):
    """SPLIT keeps prior radar_id on highest overlap; MERGE absorbs smaller prior so it never appears on radar."""
    schema_dsn, _ = isolated_pg_schema
    ensure_schema(schema_dsn)
    tstore = TopicStateStore(isolated_env["emerging_themes_state_dir"] / "topics", dsn=schema_dsn)
    tstore.save_period(
        "2026-W40",
        [
            _cluster("p1", "Big", 30, period="2026-W40"),
            _cluster("p2", "Small", 10, period="2026-W40"),
            _cluster("p3", "ParentSplit", 20, period="2026-W40"),
        ],
    )
    tstore.save_period(
        "2026-W41",
        [
            _cluster("m1", "Merged", 35, period="2026-W41"),
            _cluster("s1", "SplitWinner", 12, period="2026-W41"),
            _cluster("s2", "SplitLoser", 8, period="2026-W41"),
        ],
    )
    tstore.save_lineage_events(
        "2026-W41",
        [
            LineageEvent(transition=LineageTransition.MERGE, period="2026-W41", cluster_id="m1", prior_cluster_ids=["p1", "p2"], overlap_score=0.8),
            LineageEvent(transition=LineageTransition.SPLIT, period="2026-W41", cluster_id="s1", prior_cluster_ids=["p3"], overlap_score=0.7),
            LineageEvent(transition=LineageTransition.SPLIT, period="2026-W41", cluster_id="s2", prior_cluster_ids=["p3"], overlap_score=0.4),
        ],
    )
    set_principal("viewer", "vic", "Vic")
    r = api_client.get("/api/emerging-themes/radar")
    assert r.status_code == 200, r.text
    ids = {t["radar_id"] for t in r.json()["themes"]}
    assert "p2" not in ids
    assert "p1" in ids
    assert "p3" in ids
    assert "s1" not in ids
    assert "s2" in ids


@pytest.mark.tier2
def test_t2_radar_legacy_topic_cluster_without_source_counts_and_legacy_company_exposure():
    """Old TopicCluster JSON without source_counts validates as {}; legacy CompanyExposure with momentum loads cleanly."""
    from arp.schemas.emerging_themes import CompanyExposure

    legacy_cluster = TopicCluster.model_validate(
        {
            "cluster_id": "c_leg",
            "period": "2026-W40",
            "representative_label": "Legacy",
            "member_labels": ["Legacy"],
            "member_tag_ids": ["t1"],
            "mention_count": 3,
            "source_types": ["gdelt", "edgar_fts"],
        }
    )
    assert legacy_cluster.source_counts == {}

    legacy_exp = CompanyExposure.model_validate(
        {
            "company_id": "c1",
            "role": "enabler",
            "role_rationale": "Legacy company exposure record.",
            "momentum": 0.9,
        }
    )
    assert legacy_exp.action_strength is None
    assert legacy_exp.source_count == 0
    assert not hasattr(legacy_exp, "momentum")


@pytest.mark.tier2
def test_t2_radar_action_strength_ungrounded_returns_0_and_caps_at_100():
    """Ungrounded tags yield action_strength=0 & strongest_action_tag=None; max sources + capex clamps to 100."""
    from arp.emerging_themes.company_exposure import compute_action_strength, strongest_action_tag

    ungrounded = [ExtractedTag(mention_id="m1", label="L", claim="Claim", action_type=ActionType.CAPEX, quote="x", grounded=False)]
    assert strongest_action_tag(ungrounded) is None
    assert compute_action_strength(ungrounded, {}, 50.0) == 0

    mentions = {
        f"m{i}": RawMention(mention_id=f"m{i}", source_type=MentionSourceType.GDELT, title=f"t{i}", text="x", url=f"https://d{i}.com/a")
        for i in range(8)
    }
    grounded_many = [
        ExtractedTag(mention_id=f"m{i}", label="L", claim=f"Capex {i}", action_type=ActionType.CAPEX, quote="x", grounded=True)
        for i in range(8)
    ]
    # 60 + 6*5 + 10 = 100 (clamped)
    assert compute_action_strength(grounded_many, mentions, 20.0) == 100


@pytest.mark.tier2
def test_t2_radar_and_company_exposure_have_zero_llm_imports():
    """Anti-goal AC-26 & AC-89: radar.py and emerging_themes/company_exposure.py never import arp.llm."""
    for rel in ("arp/emerging_themes/radar.py", "arp/emerging_themes/company_exposure.py"):
        path = BACKEND_ROOT / rel
        assert path.is_file(), f"Missing expected module: {path}"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("arp.llm"), f"Forbidden arp.llm import in {rel}"
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("arp.llm"), f"Forbidden arp.llm import in {rel}"


@pytest.mark.tier2
def test_t2_radar_endpoint_requires_auth_401_in_local_mode(isolated_pg_schema, api_client, clear_auth):
    """Unauthenticated GET /api/emerging-themes/radar returns 401 in local auth mode."""
    schema_dsn, _ = isolated_pg_schema
    ensure_schema(schema_dsn)
    clear_auth()
    r = api_client.get("/api/emerging-themes/radar")
    assert r.status_code == 401


@pytest.mark.tier2
def test_t2_radar_frontend_has_no_product_wording_and_retires_recent_scans():
    """EmergingThemesDetector removes old 'Recent scans' block and contains zero 'product' wording."""
    import re

    det = read_frontend_text("src/pages/EmergingThemesDetector.tsx")
    assert "Recent scans" not in det
    visible = extract_jsx_visible_text(det)
    assert not re.search(r"\bproduct\b", visible, re.IGNORECASE), "Unexpected 'product' wording in EmergingThemesDetector.tsx"
